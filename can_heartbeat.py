#!/usr/bin/env python3
"""
Send a set of periodic CAN heartbeat messages through a USB-to-CAN adapter.

Built on python-can, so it works with most USB adapters:
  slcan    - CANable / CANtact / USBtin / Lawicel (serial, e.g. COM3)
  gs_usb   - CANable / candleLight running candleLight firmware
  pcan     - PEAK PCAN-USB (channel PCAN_USBBUS1)
  kvaser   - Kvaser Leaf etc. (channel 0)
  ixxat    - IXXAT USB-to-CAN (channel 0)
  vector   - Vector VN16xx (channel 0)
  socketcan - Linux kernel CAN interfaces (channel can0, vcan0)
  virtual  - no hardware, for testing

Install:  pip install python-can           (add pyserial for slcan)

Examples:
  python can_heartbeat.py -i slcan -c COM3 -b 500000
  python can_heartbeat.py -i pcan -c PCAN_USBBUS1 -b 250000 --config heartbeats.json
  python can_heartbeat.py -i virtual -c test --duration 5 --monitor
"""

import argparse
import json
import sys
import threading
import time
import warnings
from dataclasses import dataclass, field

import can

# On socketcan, messages with a counter are sent from a Python thread instead of the
# kernel's broadcast manager. python-can warns about that every run; it is expected here.
warnings.filterwarnings("ignore", message="SocketcanBus falls back to a thread-based cyclic task")


def _report_thread_error(args: threading.ExceptHookArgs) -> None:
    """Print a send-task failure as one line instead of a full traceback."""
    print(f"Error in {args.thread.name if args.thread else 'send task'}: {args.exc_value}",
          file=sys.stderr)


threading.excepthook = _report_thread_error

# Default heartbeat set, used when no --config file is given.
# Edit these, or put the same structure in a JSON file and pass --config.
DEFAULT_HEARTBEATS = [
    {
        # CANopen-style NMT heartbeat: COB-ID 0x700 + node id, 1 byte state
        # (0x05 = operational, 0x7F = pre-operational, 0x04 = stopped)
        "name": "CANopen node 1",
        "id": "0x701",
        "data": [0x05],
        "period_ms": 1000,
    },
    {
        # Generic heartbeat with a rolling counter in byte 0 (wraps at 255)
        "name": "ECU alive",
        "id": "0x100",
        "data": [0x00, 0xAA, 0x55, 0x00],
        "period_ms": 1000,
        "counter_byte": 0,
    },
    {
        # 29-bit extended identifier example
        "name": "Extended ID heartbeat",
        "id": "0x18FF1001",
        "extended": True,
        "data": [0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08],
        "period_ms": 1000,
    },
]


@dataclass
class Heartbeat:
    name: str
    arbitration_id: int
    data: list
    period_s: float
    extended: bool = False
    counter_byte: int | None = None
    counter_max: int = 0xFF
    _counter: int = field(default=0, repr=False)

    @classmethod
    def from_dict(cls, d: dict) -> "Heartbeat":
        arb_id = d["id"]
        arb_id = int(arb_id, 0) if isinstance(arb_id, str) else int(arb_id)
        data = [int(b, 0) if isinstance(b, str) else int(b) for b in d.get("data", [])]
        extended = bool(d.get("extended", arb_id > 0x7FF))
        hb = cls(
            name=d.get("name", hex(arb_id)),
            arbitration_id=arb_id,
            data=data,
            period_s=float(d["period_ms"]) / 1000.0,
            extended=extended,
            counter_byte=d.get("counter_byte"),
            counter_max=int(d.get("counter_max", 0xFF)),
        )
        hb.validate()
        return hb

    def validate(self) -> None:
        if len(self.data) > 8:
            raise ValueError(f"{self.name}: classic CAN data is at most 8 bytes")
        if any(not 0 <= b <= 0xFF for b in self.data):
            raise ValueError(f"{self.name}: data bytes must be 0-255")
        if self.period_s <= 0:
            raise ValueError(f"{self.name}: period_ms must be > 0")
        limit = 0x1FFFFFFF if self.extended else 0x7FF
        if not 0 <= self.arbitration_id <= limit:
            raise ValueError(f"{self.name}: id {self.arbitration_id:#x} out of range")
        if self.counter_byte is not None and not 0 <= self.counter_byte < len(self.data):
            raise ValueError(f"{self.name}: counter_byte outside data length")

    def to_message(self) -> can.Message:
        return can.Message(
            arbitration_id=self.arbitration_id,
            data=bytearray(self.data),
            is_extended_id=self.extended,
        )

    def bump_counter(self, msg: can.Message) -> None:
        """Called by python-can before each periodic send; updates the counter byte."""
        msg.data[self.counter_byte] = self._counter
        self._counter = (self._counter + 1) % (self.counter_max + 1)


def load_heartbeats(path: str | None) -> list[Heartbeat]:
    if path:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            raw = raw.get("heartbeats", [])
    else:
        raw = DEFAULT_HEARTBEATS
    if not raw:
        raise ValueError("No heartbeats defined")
    return [Heartbeat.from_dict(d) for d in raw]


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Send periodic CAN heartbeat messages.")
    p.add_argument("-i", "--interface", default="slcan",
                   help="python-can interface: slcan, gs_usb, pcan, kvaser, ixxat, vector, virtual... (default: slcan)")
    p.add_argument("-c", "--channel", default="COM3",
                   help="Adapter channel, e.g. COM3, PCAN_USBBUS1, 0 (default: COM3)")
    p.add_argument("-b", "--bitrate", type=int, default=250000,
                   help="CAN bitrate in bit/s (default: 250000)")
    p.add_argument("--config", help="JSON file with the heartbeat list (default: built-in set)")
    p.add_argument("--duration", type=float, default=None,
                   help="Stop after this many seconds (default: run until Ctrl+C)")
    p.add_argument("--monitor", action="store_true",
                   help="Print frames received on the bus while running")
    p.add_argument("--list", action="store_true",
                   help="List detectable adapters and exit")
    return p.parse_args()


def list_adapters() -> None:
    configs = can.detect_available_configs()
    if not configs:
        print("No adapters detected (slcan adapters only show as serial COM ports).")
    for cfg in configs:
        print(cfg)


def open_bus(args: argparse.Namespace) -> can.BusABC:
    kwargs = {"interface": args.interface, "channel": args.channel, "bitrate": args.bitrate}
    if args.interface == "gs_usb":
        # gs_usb uses index rather than a named channel
        kwargs["index"] = int(args.channel) if str(args.channel).isdigit() else 0
    if args.interface == "virtual":
        kwargs["receive_own_messages"] = True
    if args.interface == "socketcan":
        check_socketcan_up(args.channel)
        # Lets --monitor show every message this script sends, like on the other interfaces
        kwargs["receive_own_messages"] = True
    return can.Bus(**kwargs)


def check_socketcan_up(channel: str) -> None:
    """Fail early if a Linux CAN interface exists but is down: sends would fail silently."""
    try:
        with open(f"/sys/class/net/{channel}/flags", encoding="ascii") as f:
            flags = int(f.read().strip(), 16)
    except (OSError, ValueError):
        return  # interface missing or unreadable: python-can reports that itself
    if not flags & 0x1:  # IFF_UP
        raise OSError(f"{channel} is down. Bring it up first, e.g.: sudo ip link set {channel} up")


def send_task_failed(task: can.broadcastmanager.CyclicSendTaskABC) -> bool:
    """True if a thread-based periodic send task has stopped after an error."""
    thread = getattr(task, "thread", None)
    return thread is not None and not thread.is_alive()


def main() -> int:
    args = parse_args()
    if args.list:
        list_adapters()
        return 0

    try:
        heartbeats = load_heartbeats(args.config)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as e:
        print(f"Config error: {e}", file=sys.stderr)
        return 1

    try:
        bus = open_bus(args)
    except (can.CanError, OSError, ValueError, ImportError) as e:
        print(f"Could not open {args.interface} on {args.channel}: {e}", file=sys.stderr)
        return 1

    tasks = []
    try:
        rate = ("bitrate set with ip link" if args.interface == "socketcan"
                else f"{args.bitrate} bit/s")
        print(f"Bus open: {bus.channel_info} @ {rate}")
        for hb in heartbeats:
            modifier = hb.bump_counter if hb.counter_byte is not None else None
            task = bus.send_periodic(hb.to_message(), hb.period_s, modifier_callback=modifier)
            tasks.append(task)
            id_fmt = f"{hb.arbitration_id:08X}" if hb.extended else f"{hb.arbitration_id:03X}"
            print(f"  started {hb.name:<24} id={id_fmt}  every {hb.period_s * 1000:.0f} ms"
                  f"  data={bytes(hb.data).hex(' ').upper()}"
                  + (f"  counter@byte{hb.counter_byte}" if modifier else ""))
        print("Sending heartbeats - press Ctrl+C to stop.")

        end = time.monotonic() + args.duration if args.duration else None
        while end is None or time.monotonic() < end:
            if args.monitor:
                msg = bus.recv(timeout=0.2)
                if msg is not None:
                    print(msg)
            else:
                time.sleep(0.2)
            if any(send_task_failed(t) for t in tasks):
                print("A heartbeat stopped sending after a CAN error - exiting.", file=sys.stderr)
                return 1
    except KeyboardInterrupt:
        print("\nStopping...")
    except can.CanError as e:
        print(f"CAN error: {e}", file=sys.stderr)
        return 1
    finally:
        for t in tasks:
            try:
                t.stop()
            except Exception:
                pass
        bus.shutdown()
        print("Bus closed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

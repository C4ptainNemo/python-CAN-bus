# CAN Heartbeat Sender

`can_heartbeat.py` sends a list of CAN messages over and over at fixed intervals through a USB-to-CAN adapter. Each message repeats on its own timer, so you can make a bus look like other devices are alive on it.

It is built on [python-can](https://python-can.readthedocs.io/), so it works with most common USB-to-CAN adapters.

## Supported adapters

| Interface (`-i`) | Adapters | Channel (`-c`) example |
|---|---|---|
| `slcan` | CANable, CANtact, USBtin, Lawicel (serial/slcan firmware) | `COM3` |
| `gs_usb` | CANable or candleLight running candleLight firmware | `0` |
| `pcan` | PEAK PCAN-USB | `PCAN_USBBUS1` |
| `kvaser` | Kvaser Leaf and similar | `0` |
| `ixxat` | IXXAT USB-to-CAN | `0` |
| `vector` | Vector VN16xx | `0` |
| `socketcan` | Linux only: any adapter with a kernel driver (CANable/candleLight, PEAK, Kvaser and others) | `can0` |
| `virtual` | No hardware, for testing | any name, e.g. `test` |

The channel examples above are for Windows. On Linux, see [Using it on Linux](#using-it-on-linux).

## 1. Install

You need Python 3.10 or newer. In this folder, run:

```
pip install -r requirements.txt
```

This installs `python-can` and `pyserial`. PEAK, Kvaser, IXXAT and Vector adapters also need their maker's driver installed in Windows.

On Linux, install into a virtual environment instead. See [Using it on Linux](#using-it-on-linux).

## 2. Find your adapter

```
python can_heartbeat.py --list
```

This prints the adapters python-can can detect. A CANable or other serial (slcan) adapter won't appear in this list. For those, open Device Manager and look under "Ports (COM & LPT)" for the COM port number.

## 3. Run it

```
python can_heartbeat.py -i <interface> -c <channel> -b <bitrate> [options]
```

| Option | Meaning | Default |
|---|---|---|
| `-i`, `--interface` | Adapter type (see the table above) | `slcan` |
| `-c`, `--channel` | Adapter channel, e.g. `COM3`, `PCAN_USBBUS1`, `0` | `COM3` |
| `-b`, `--bitrate` | Bus speed in bit/s. It must match the other devices on the bus | `250000` |
| `--config FILE` | JSON file with the messages to send | the built-in set |
| `--duration N` | Stop after N seconds | runs until Ctrl+C |
| `--monitor` | Also print every message seen on the bus | off |
| `--list` | List detectable adapters and exit | |

Press **Ctrl+C** to stop. The script then stops all its timers and closes the adapter.

### Examples

Try it with no hardware, for 5 seconds, printing the messages it sends:

```
python can_heartbeat.py -i virtual -c test --duration 5 --monitor
```

CANable with slcan firmware on COM3 at 500 kbit/s:

```
python can_heartbeat.py -i slcan -c COM3 -b 500000
```

PEAK PCAN-USB at 250 kbit/s, using your own message list:

```
python can_heartbeat.py -i pcan -c PCAN_USBBUS1 -b 250000 --config heartbeats.json
```

### What you should see

Running the virtual-bus example with `--config heartbeats.json` added prints:

```
Bus open: Virtual bus channel test @ 250000 bit/s
  started CANopen node 1           id=701  every 1000 ms  data=05
  started ECU alive                id=100  every 100 ms  data=00 AA 55 00  counter@byte0
  started Extended ID heartbeat    id=18FF1001  every 500 ms  data=01 02 03 04 05 06 07 08
Sending heartbeats - press Ctrl+C to stop.
```

With `--monitor`, each message on the bus is also printed as it arrives.

## 4. Choose which messages to send

Edit `heartbeats.json` and pass it with `--config heartbeats.json`. The file holds a list of messages under `"heartbeats"`:

```json
{
  "heartbeats": [
    { "name": "CANopen node 1", "id": "0x701", "data": [5], "period_ms": 1000 },
    { "name": "ECU alive", "id": "0x100", "data": [0, 170, 85, 0], "period_ms": 100, "counter_byte": 0 },
    { "name": "Extended ID heartbeat", "id": "0x18FF1001", "extended": true,
      "data": [1, 2, 3, 4, 5, 6, 7, 8], "period_ms": 500 }
  ]
}
```

### Fields

| Field | Required | Meaning |
|---|---|---|
| `id` | yes | Message ID, in hex as a string (`"0x100"`) or as a plain number. IDs above `0x7FF` automatically use the 29-bit extended format. |
| `period_ms` | yes | How often the message is sent, in milliseconds. |
| `data` | no | 0 to 8 bytes, each 0–255. Write them as numbers (`170`) or hex strings (`"0xAA"`). |
| `name` | no | Label shown in the console. Defaults to the ID. |
| `extended` | no | `true` to force the 29-bit extended ID format. |
| `counter_byte` | no | Which data byte (counting from 0) to use as a counter that goes up by 1 on every send. Use this when the receiving device checks a counter to confirm the sender is alive. |
| `counter_max` | no | Value at which the counter wraps back to 0. Defaults to 255. |

If you don't pass `--config`, the script uses the `DEFAULT_HEARTBEATS` list near the top of `can_heartbeat.py`, which holds the same three example messages but sends each one every 1000 ms.

### The example messages

- **CANopen node 1** (`0x701`): a CANopen heartbeat for node 1. The ID is `0x700` plus the node number, and the single data byte is the node state: `0x05` operational, `0x7F` pre-operational, `0x04` stopped.
- **ECU alive** (`0x100`): a generic heartbeat every 100 ms, with a counter in byte 0.
- **Extended ID heartbeat** (`0x18FF1001`): an example of a 29-bit ID with 8 data bytes.

## Using it on Linux

The script works the same way on Linux. It has been tested on Ubuntu with Python 3.10 and 3.14, using the `virtual` bus and a `vcan` interface. Three things are different from Windows: how you install it, what the adapter is called, and where the bitrate is set.

### Install

Ubuntu and Debian don't allow `pip install` into the system Python, so use a virtual environment:

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

If `python3 -m venv` fails, install the missing package with `sudo apt install python3-venv` first.

Once the environment is active, you can run the script directly:

```
./can_heartbeat.py -i socketcan -c can0
```

### Adapters with a kernel driver (most USB adapters)

On Linux, the kernel has built-in drivers for most USB-to-CAN adapters. These include CANable and candleLight with candleLight firmware, PEAK PCAN-USB, and Kvaser. The adapter appears as a network interface called `can0` (or `can1`, and so on). Use the `socketcan` interface for these, not `gs_usb`, `pcan` or `kvaser`.

1. Plug in the adapter and check that it appears:

   ```
   ip link show type can
   ```

2. Set the bitrate and bring the interface up:

   ```
   sudo ip link set can0 type can bitrate 250000
   sudo ip link set can0 up
   ```

3. Run the script:

   ```
   ./can_heartbeat.py -i socketcan -c can0
   ```

With `socketcan`, the script's `-b` option has no effect: the bus runs at whatever bitrate you set with `ip link` in step 2. To change the bitrate, run `sudo ip link set can0 down`, then repeat step 2.

`--monitor` shows both the script's own messages and those from other devices. On a real bus, seeing the script's own messages in the monitor also confirms that another device acknowledged them. You can also watch the bus from a second terminal with `candump can0`, from the `can-utils` package (`sudo apt install can-utils`).

### Serial (slcan) adapters

A CANable or similar adapter with slcan firmware appears as a serial port, usually `/dev/ttyACM0` (sometimes `/dev/ttyUSB0`). Pass that as the channel:

```
./can_heartbeat.py -i slcan -c /dev/ttyACM0 -b 250000
```

For slcan adapters, `-b` does set the bitrate.

Your user needs to be in the `dialout` group to open serial ports. If you get "Permission denied", run this, then log out and back in:

```
sudo usermod -aG dialout $USER
```

### Testing without hardware: virtual CAN (vcan)

Linux has a software CAN interface, `vcan`, that behaves like a real bus but needs no adapter:

```
sudo modprobe vcan
sudo ip link add dev vcan0 type vcan
sudo ip link set vcan0 up
./can_heartbeat.py -i socketcan -c vcan0 --monitor
```

Other programs, such as `candump vcan0`, can listen on `vcan0` at the same time. The `vcan0` interface goes away when the machine restarts. The `-i virtual` option from the examples above also works on Linux and needs no setup.

### Notes

- `--list` prints a dozen or so warnings on Linux about adapter drivers that aren't installed. These are harmless. The `/dev/ttyS*` entries it lists are the machine's built-in serial ports, not CAN adapters. To find SocketCAN adapters, use `ip link show type can` instead.
- If the interface exists but is down, the script stops straight away with an error that shows the command to bring it up.
- If sending fails while the script is running (for example, the interface goes down), it prints the error and exits with code 1 instead of carrying on.

## Troubleshooting

| Problem | What to check |
|---|---|
| `Could not open ...` | The COM port or channel is correct; no other program (such as a CAN viewer) is using the adapter; the adapter's driver is installed. |
| `Config error: ...` | The JSON is valid, every message has `id` and `period_ms`, data has at most 8 bytes, and `counter_byte` points to a byte that exists. |
| Bus errors, or the adapter stops sending | The bitrate matches the other devices, and at least one other device is on the bus. A lone adapter has nothing to acknowledge its messages and will report errors. |
| `gs_usb` won't open | Give a number for `-c` (`0`, `1`, …), not a COM port. |
| A message with more than 8 bytes is rejected | The script supports standard CAN only, not CAN FD. |

## License

Released under the MIT License. See [LICENSE](LICENSE).

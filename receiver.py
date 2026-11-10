#!/usr/bin/env python3
"""Run on UNO Q Linux: BLE notifications -> Arduino Router -> USB monitor."""
import argparse
import asyncio
import re
import sys


def decode_adc(data, encoding):
    """One complete reading per notification. -1 means invalid / silence."""
    try:
        if encoding == 'uint16-le':
            if len(data) != 2:
                return -1
            raw = int.from_bytes(data, 'little')
        else:
            text = bytes(data).decode('ascii').strip()
            if encoding == 'text':
                raw = int(text)
            elif encoding == 'csv':
                fields = text.split(',')
                if len(fields) != 3 or fields[2].strip() != 'OK':
                    return -1
                raw = int(fields[1])
            else:
                match = re.search(r'\bADC:\s*(\d+)\s*\|', text)
                if not match or 'SATURATED' in text or 'INVALID' in text:
                    return -1
                raw = int(match.group(1))
        return raw if 4 < raw < 4091 else -1
    except (ValueError, UnicodeError):
        return -1


async def run(args):
    from bleak import BleakClient, BleakScanner
    if args.scan:
        devices = await BleakScanner.discover(timeout=10, return_adv=True)
        for device, advertisement in devices.values():
            print(device.address, advertisement.local_name or device.name,
                  advertisement.service_uuids)
        return

    bridge = None
    if not args.inspect and not args.monitor:
        from arduino.router_bridge import Bridge
        bridge = Bridge()
        if not await asyncio.to_thread(bridge.connect, timeout=5):
            bridge.disconnect()
            raise RuntimeError('Cannot connect to UNO Q Arduino Router. Check its service and permissions.')
    try:
        while True:
            try:
                print('Looking for ESP32...', flush=True)
                if args.address:
                    device = await BleakScanner.find_device_by_address(args.address, timeout=10)
                else:
                    device = await BleakScanner.find_device_by_name(args.name, timeout=10)
                if device is None:
                    raise RuntimeError('BLE device not found; check power and advertising.')
                async with BleakClient(device) as client:
                    if args.inspect:
                        for service in client.services:
                            print('Service:', service.uuid)
                            for characteristic in service.characteristics:
                                print('  Characteristic:', characteristic.uuid, characteristic.properties)
                        return
                    characteristic = client.services.get_characteristic(args.characteristic)
                    if characteristic is None or not any(p in characteristic.properties for p in ('notify', 'indicate')):
                        raise ValueError('Selected characteristic does not support notifications/indications.')
                    latest = asyncio.Queue(maxsize=1)

                    def on_data(_, data):
                        # Drop old readings instead of building up audible latency.
                        if latest.full():
                            latest.get_nowait()
                        latest.put_nowait(bytes(data))

                    await client.start_notify(characteristic, on_data)
                    print('Connected; monitoring BLE packets. Ctrl+C stops.' if args.monitor else
                          'Connected; forwarding ADC readings. Ctrl+C stops.', flush=True)
                    last_print = 0
                    while client.is_connected:
                        try:
                            packet = await asyncio.wait_for(latest.get(), timeout=0.5)
                        except asyncio.TimeoutError:
                            packet = None
                        if args.monitor:
                            if packet is None:
                                print('Connected, but no notification for 0.5 seconds.', flush=True)
                            elif asyncio.get_running_loop().time() - last_print >= 0.2:
                                print(f'BLE payload: {packet!r}', flush=True)
                                last_print = asyncio.get_running_loop().time()
                            continue
                        raw = decode_adc(packet, args.encoding) if packet is not None else -1
                        accepted = await asyncio.to_thread(bridge.call, 'flex_receive', raw, timeout=2)
                        if accepted is not True:
                            raise RuntimeError('UNO Q sketch did not accept flex_receive.')
                    # The sketch watchdog silences output within one second.
            except ValueError:
                raise  # Configuration errors should be fixed, not retried forever.
            except Exception as error:
                print(f'Connection error: {error}. Retrying in 3 seconds.', file=sys.stderr, flush=True)
                if args.inspect:
                    raise
                await asyncio.sleep(3)
    finally:
        if bridge:
            bridge.disconnect()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scan', action='store_true', help='List nearby advertising BLE devices')
    device = parser.add_mutually_exclusive_group()
    device.add_argument('--name', default='FlexSensor', help='Exact advertised ESP32 name (default: FlexSensor)')
    device.add_argument('--address', help='BLE address from --scan (preferred if names repeat)')
    parser.add_argument('--inspect', action='store_true', help='List services and characteristic UUIDs')
    parser.add_argument('--monitor', action='store_true', help='Print raw BLE data on Linux; no forwarding sketch or Router needed')
    parser.add_argument('--characteristic', default='732a1001-41c2-4d85-9ad5-28c06f28e391', help='UUID of the flex sensor notification characteristic')
    parser.add_argument('--encoding', choices=['text', 'csv', 'legacy', 'uint16-le'], default='text')
    args = parser.parse_args()
    if not args.scan and not (args.name or args.address):
        parser.error('Provide --name or --address, or use --scan')
    if not args.scan and not args.inspect and not args.characteristic:
        parser.error('Provide --characteristic, or use --inspect to discover it')
    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        return 0
    except Exception as error:
        print(f'Error: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
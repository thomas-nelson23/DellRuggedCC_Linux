import os

from dellruggedcc import buttons


def test_listener_reads_key_presses(fake_hw):
    dev = fake_hw / "dev/input/event7"
    dev.parent.mkdir(parents=True)
    os.mkfifo(dev)
    (fake_hw / "proc/bus/input/devices").write_text(
        'N: Name="AT Translated Set 2 keyboard"\nH: Handlers=sysrq kbd event3 leds\n\n'
        'N: Name="Intel HID events"\nH: Handlers=kbd event7\n'
    )
    devices = buttons.button_devices()
    assert devices == [("Intel HID events", "/dev/input/event7")]  # the main keyboard is not watched

    writer = os.open(dev, os.O_RDWR | os.O_NONBLOCK)
    listener = buttons.Listener(devices)
    try:
        ev = buttons.EVENT
        os.write(writer, ev.pack(0, 0, 4, 4, 0xF7) + ev.pack(0, 0, 1, 148, 1) + ev.pack(0, 0, 1, 148, 0))
        assert listener.poll(1.0) == [(148, "Intel HID events")]
        assert buttons.key_name(148) == "KEY_PROG1" and buttons.key_name(999) == "KEY_999"
    finally:
        listener.close()
        os.close(writer)


def test_config_round_trip():
    cfg = buttons.load_config()
    assert cfg["bindings"] == []
    cfg["bindings"].append({"code": 148, "label": "P1", "type": "action", "value": "stealth-toggle"})
    buttons.save_config(cfg)
    assert buttons.load_config()["bindings"][0]["value"] == "stealth-toggle"

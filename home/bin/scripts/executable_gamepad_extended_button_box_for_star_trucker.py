#!/usr/bin/python3
# This creates 2 new input devices. The end goal is to add a shift layer
# using the D-pad-down button as a modifier.
# A copy of the original input is created to prevent firing event for those actions,
# a new generic peripheral is created because extended buttons on the mqin controller
# are not recognized by the game Star Trucker. So those extra buttons are sent
# to a generic peripheral

from evdev import InputDevice, UInput, AbsInfo, ecodes as e
from threading import Thread

dev = InputDevice("/dev/input/event22")

CHORDS = {
    e.BTN_SOUTH: e.BTN_TRIGGER,
    e.BTN_EAST:  e.BTN_THUMB,
    e.BTN_NORTH: e.BTN_THUMB2,
    e.BTN_C:     e.BTN_TOP,

    # Shoulder buttons
    e.BTN_WEST:  e.BTN_TOP2,
    e.BTN_Z:     e.BTN_PINKIE,
}

# Original gamepad capabilities, unchanged.
caps = dev.capabilities(absinfo=True)
caps.pop(e.EV_SYN, None)

# Separate generic joystick with four buttons.
# Dummy axes help Linux recognise it as a joystick.
box_caps = {
    e.EV_KEY: list(CHORDS.values()),
    e.EV_ABS: [
        (e.ABS_X, AbsInfo(0, -32767, 32767, 0, 0, 0)),
        (e.ABS_Y, AbsInfo(0, -32767, 32767, 0, 0, 0)),
    ],
}

modifier = False
pressed = {}

def forward_ff(ui, dev):
    effects = {}

    for event in ui.read_loop():
        if event.type == e.EV_UINPUT:

            if event.code == e.UI_FF_UPLOAD:
                upload = ui.begin_upload(event.value)
                vid = upload.effect.id
                try:
                    upload.effect.id = effects.get(vid, -1)
                    effects[vid] = dev.upload_effect(upload.effect)
                    upload.retval = 0
                    print("FF upload:", vid, flush=True)
                except OSError as exc:
                    upload.retval = -exc.errno
                finally:
                    upload.effect.id = vid
                    ui.end_upload(upload)

            elif event.code == e.UI_FF_ERASE:
                erase = ui.begin_erase(event.value)
                try:
                    dev.erase_effect(effects[erase.effect_id])
                    effects.pop(erase.effect_id)
                    erase.retval = 0
                except OSError as exc:
                    erase.retval = -exc.errno
                except KeyError:
                    erase.retval = -22
                finally:
                    ui.end_erase(erase)

        elif event.type == e.EV_FF:
            if event.code in effects:
                dev.write(e.EV_FF, effects[event.code], event.value)
                print("FF playback:", event.value, flush=True)
            elif event.code in (e.FF_GAIN, e.FF_AUTOCENTER):
                if event.code in dev.capabilities().get(e.EV_FF, []):
                    dev.write_event(event)


with dev.grab_context(), UInput(
    caps,
    name=dev.name,
    bustype=dev.info.bustype,
    vendor=dev.info.vendor,
    product=dev.info.product,
    version=dev.info.version,
    input_props=dev.input_props(),
) as gamepad, UInput(
    box_caps,
    name="Star Trucker Button Box",
    bustype=e.BUS_USB,
    vendor=0x1209,
    product=0x0001,
    version=1,
) as buttonbox:

    print("Gamepad:", gamepad.device.path)
    print("Button box:", buttonbox.device.path)

    Thread(
        target=forward_ff,
        args=(gamepad, dev),
        daemon=True,
    ).start()

    axes = {
        code: info
        for code, info in dev.capabilities(absinfo=True)[e.EV_ABS]
        if code not in (e.ABS_HAT0X, e.ABS_HAT0Y)
    }

    axis_values = {
        code: info.value
        for code, info in axes.items()
    }

    def refresh_axes():
        for code, value in axis_values.items():
            info = axes[code]

            delta = max(1, info.fuzz * 2 + 1)

            temporary = (
                value + delta
                if value + delta <= info.max
                else value - delta
            )

            temporary = max(info.min, min(info.max, temporary))
            gamepad.write(e.EV_ABS, code, temporary)

        gamepad.syn()

        for code, value in axis_values.items():
            gamepad.write(e.EV_ABS, code, value)

        gamepad.syn()

    for event in dev.read_loop():

        if event.type == e.EV_ABS and event.code in axis_values:
            axis_values[event.code] = event.value

        if event.type == e.EV_ABS and event.code == e.ABS_HAT0Y:
            modifier = event.value == 1
            gamepad.write(e.EV_ABS, e.ABS_HAT0Y,
                          0 if modifier else event.value)
            continue

        if event.type == e.EV_KEY and event.code in CHORDS:
            if event.value == 1:
                shifted = pressed.setdefault(event.code, modifier)
            elif event.value == 0:
                shifted = pressed.pop(event.code, False)
            else:
                shifted = pressed.get(event.code, False)

            if shifted:
                buttonbox.write(
                    e.EV_KEY, CHORDS[event.code], event.value
                )
                buttonbox.syn()
                refresh_axes()
            else:
                gamepad.write_event(event)

            continue

        if event.type != e.EV_FF:
            gamepad.write_event(event)

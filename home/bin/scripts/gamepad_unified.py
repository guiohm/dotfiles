# This create a device recognized as a controler by wine.
# It is x-box like, but has a shift layer or chords added
# triggered by pressing D-pad-down + any of A, B, X, Y.
# Sadly some games like Star Trucker ignore the added buttons

from evdev import InputDevice, UInput, ecodes as e
from threading import Thread

dev = InputDevice("/dev/input/event22")

caps = dev.capabilities(absinfo=True)

# Generate generic joystick button codes.
original_buttons = caps[e.EV_KEY]

normal = {
    # Face buttons
    e.BTN_SOUTH: e.BTN_TRIGGER,
    e.BTN_EAST:  e.BTN_THUMB,
    e.BTN_C:     e.BTN_THUMB2,
    e.BTN_NORTH: e.BTN_TOP,

    # Shoulder buttons
    e.BTN_WEST:  e.BTN_TOP2,
    e.BTN_Z:     e.BTN_PINKIE,

    # Select / Start
    e.BTN_TL:    e.BTN_BASE,
    e.BTN_TR:    e.BTN_BASE2,

    # Thumbstick clicks
    e.BTN_TL2:   e.BTN_BASE3,
    e.BTN_TR2:   e.BTN_BASE4,
}

chords = {
    e.BTN_SOUTH: e.BTN_BASE5,
    e.BTN_EAST:  e.BTN_BASE6,
    e.BTN_C:     e.BTN_TRIGGER_HAPPY1,
    e.BTN_NORTH: e.BTN_TRIGGER_HAPPY2,
}

# Allocate remaining physical buttons.
available_buttons = (
    list(range(0x128, 0x130))
    + list(range(0x2c0, 0x2e8))
)

remaining = [
    btn for btn in original_buttons
    if btn not in normal
]

normal.update(zip(remaining, available_buttons))

# Expose only joystick axes, buttons, and force feedback.
caps = {
    e.EV_ABS: caps[e.EV_ABS],
    e.EV_KEY: list(normal.values()) + list(chords.values()),
    e.EV_FF: dev.capabilities()[e.EV_FF],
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
    name="Star Trucker Extended Joystick",
    max_effects=dev.ff_effects_count,
    bustype=e.BUS_USB,
    vendor=0x1209,
    product=0x0002,
    version=1,
) as ui:

    print("Virtual joystick:", ui.device.path)

    Thread(
        target=forward_ff,
        args=(ui, dev),
        daemon=True,
    ).start()

    for event in dev.read_loop():

        if event.type == e.EV_ABS:
            if event.code == e.ABS_HAT0Y:
                modifier = event.value == 1
                ui.write(event.type, event.code,
                         0 if modifier else event.value)
            else:
                ui.write_event(event)

        elif event.type == e.EV_KEY and event.code in normal:
            if event.value == 1:
                target = pressed.setdefault(
                    event.code,
                    chords.get(event.code, normal[event.code])
                    if modifier else normal[event.code]
                )
            elif event.value == 0:
                target = pressed.pop(
                    event.code, normal[event.code]
                )
            else:
                target = pressed.get(
                    event.code, normal[event.code]
                )

            print(e.BTN.get(event.code), "->",
                e.BTN.get(target), event.value, flush=True)
            ui.write(e.EV_KEY, target, event.value)

        elif event.type == e.EV_SYN:
            if event.code == e.SYN_REPORT:
                ui.syn()


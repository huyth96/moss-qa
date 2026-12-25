"""Machine ids and run limits.

A slot is a profile id. 1..12 are the retired MuMu machines, kept only as
history. Phones plugged in over USB are 101, 102… in order of first sight.
"""
MUMU = range(1, 13)
USB_BASE = 100
MAX_BATCH = 30
DEFAULT_BATCH = 12
DEFAULT_GOAL = 12
MAX_GOAL = 50
DEFAULT_STEPS = [{'type': 'random', 'count': 15}]


def is_usb(n):
    return type(n) is int and n > USB_BASE


def is_slot(n):
    return is_usb(n) or type(n) is int and n in MUMU


def number(n):
    """Short label of a machine: 101 -> '01', 3 -> 'M03'."""
    return f'{n - USB_BASE:02}' if is_usb(n) else f'M{n:02}'


def legacy_name(n):
    return f'MuMu {n:02}'


def listed(names, unit):
    """Short list for a message: 'A, B, C và 2 máy khác'."""
    rest = len(names) - 3
    return ', '.join(names[:3]) + (f' và {rest} {unit} khác' if rest > 0 else '')

"""Ce que dit le son d'un appel, sans l'oreille : sa force, et si ce n'est qu'une sonnerie."""

from __future__ import annotations

from shared.voice.ear import SAMPLE_RATE

# Une tonalité a une ou deux notes, trois dans certains pays. Une voix en a des dizaines, qui
# bougent sans cesse.
_MAX_NOTES = 3
_NOTE_WIDTH_HZ = 15
# Ce qui reste du son une fois ses notes retirées. Un mot dit par-dessus en laisse bien plus.
_MAX_REST = 0.1


def loudness(sound: bytes) -> float:
    """Force du son, de 0 (rien du tout) à 1.

    Args:
        sound: Un morceau, au format de l'oreille.
    """
    import numpy

    points = numpy.frombuffer(sound, numpy.float32)
    return float(numpy.abs(points).max()) if len(points) else 0.0


def is_tone(sound: bytes) -> bool:
    """Le son n'est fait que de quelques notes fixes : sonnerie, « occupé » ou bip.

    L'oreille y entend parfois un mot.

    Args:
        sound: Un morceau, au format de l'oreille.
    """
    import numpy

    points = numpy.frombuffer(sound, numpy.float32)
    energy = numpy.square(numpy.abs(numpy.fft.rfft(points)))
    whole = float(energy.sum())
    if not whole:
        return False
    width = max(1, _NOTE_WIDTH_HZ * len(points) // SAMPLE_RATE)
    for _ in range(_MAX_NOTES):
        loudest = int(energy.argmax())
        energy[max(0, loudest - width) : loudest + width + 1] = 0.0
    return float(energy.sum()) < whole * _MAX_REST

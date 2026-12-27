"""Camera images stay in memory, and only until they have been judged. The app never writes them to a file.

It therefore has nothing to tidy up on disk: it does not search folders and does not delete files.
"""
import gc
import weakref

_images = weakref.WeakSet()


class CameraImage:
    def __init__(self, data):
        self.data = bytearray(data)
        _images.add(self)

    def delete(self):
        self.data[:] = bytes(len(self.data))  # overwrite first, then release
        self.data.clear()


def count():
    """How many camera images still hold data. This looks at the images themselves and is not a tally."""
    gc.collect()
    return sum(1 for image in list(_images) if image.data)

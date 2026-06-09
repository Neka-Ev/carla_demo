from __future__ import print_function

import glob
import os
import sys


def setup_carla_path():
    """Append the CARLA PythonAPI egg to sys.path before importing carla."""
    try:
        egg_path = glob.glob('../carla/dist/carla-*%d.%d-%s.egg' % (
            sys.version_info.major,
            sys.version_info.minor,
            'win-amd64' if os.name == 'nt' else 'linux-x86_64'))[0]
        if egg_path not in sys.path:
            sys.path.append(egg_path)
    except IndexError:
        pass


setup_carla_path()

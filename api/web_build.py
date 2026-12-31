"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Which version of the website is the server serving?

The build id is a short hash of the website files (everything in web/ except the maps folder, which is
large and changes on its own schedule). The stream sends it to each browser when it connects. A page that
sees a different id than the one it started with knows a new version was deployed and offers a reload.
No version numbers to remember: change any file in web/ and the id changes by itself.
"""

import hashlib
import os

import config


def current():
    """ Short content hash of the website files, or None when there is no website folder. """
    root = config.WEB_DIR
    if not os.path.isdir(root):
        return None
    digest = hashlib.sha1()
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d != "maps")
        for name in sorted(files):
            path = os.path.join(folder, name)
            digest.update(os.path.relpath(path, root).encode())
            with open(path, "rb") as f:
                digest.update(f.read())
    return digest.hexdigest()[:12]

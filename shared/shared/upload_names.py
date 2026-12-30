"""
Names of files in the upload tree.

One rule for what kind of file a name stands for, shared by ingestion (which
handler a new file goes to) and the API (which rejected files get a preview).
"""


def base_extension(filename: str) -> str:
    """
    Extension to route on, in lowercase, ignoring Pure-FTPd's AutoRename suffix.

    Pure-FTPd appends .1, .2 when a name already exists, so ``IMG.JPG.1``
    still routes as a jpg. A name without an extension gives ''.
    """
    parts = filename.lower().split('.')
    if len(parts) < 2:
        return ''
    if parts[-1].isdigit() and len(parts) > 2:
        return parts[-2]
    return parts[-1]

"""Every read and write in a session's artifact folder. The session owns what is in there, so a name
may be a symlink to a host file, a pipe that never answers, or change between a check and its use.
So: each part of the path below the folder is opened from the one above it and never through a
symlink, only a regular file is read, the checks are made on the open file, a read is capped, and a
write makes a new file and moves it into place. Anything else is an OSError."""
import contextlib
import errno
import json
import os
import secrets
import stat as st

JSON_MAX = 1024 * 1024  # a result file the worker reads
DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC


class TooLarge(OSError):
    pass


@contextlib.contextmanager
def opened(folder, parts, make=False, mode=0o777):
    """The directory `parts` below the folder, as a descriptor; `mode` of one it makes."""
    fd = os.open(folder, DIR)
    try:
        for p in parts:
            if make:
                with contextlib.suppress(FileExistsError):
                    os.mkdir(p, mode, dir_fd=fd)
            below = os.open(p, DIR | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = below
        yield fd
    finally:
        os.close(fd)


def split(rel):
    """A path below the folder as (its directories, its name)."""
    parts = [p for p in str(rel).split("/") if p not in ("", ".")]
    if not parts or ".." in parts or "\0" in str(rel):
        raise OSError(errno.EINVAL, "not a path in the session's folder", str(rel))
    return parts[:-1], parts[-1]


def stat(folder, rel):
    """The regular file's stat; OSError when it is anything else."""
    dirs, name = split(rel)
    with opened(folder, dirs) as d:
        s = os.stat(name, dir_fd=d, follow_symlinks=False)
    if not st.S_ISREG(s.st_mode):
        raise OSError(errno.EINVAL, "not a regular file", str(rel))
    return s


def is_file(folder, rel):
    try:
        return bool(stat(folder, rel))
    except OSError:
        return False


def names(folder, rel):
    """What a directory in the folder holds; none when it is not there, or not a directory."""
    try:
        with opened(folder, [*split(rel)[0], split(rel)[1]]) as d:
            return os.listdir(d)
    except OSError:
        return []


@contextlib.contextmanager
def regular(folder, rel):
    """The regular file, open to read."""
    dirs, name = split(rel)
    with opened(folder, dirs) as d:  # O_NONBLOCK: opening a pipe returns at once, and is then refused
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=d)
    try:
        if not st.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(errno.EINVAL, "not a regular file", str(rel))
        with os.fdopen(fd, "rb", closefd=False) as f:
            yield f
    finally:
        os.close(fd)


def read(folder, rel, limit):
    """The regular file's bytes; TooLarge past the limit."""
    with regular(folder, rel) as f:
        data = f.read(limit + 1)  # the cap holds even while the session goes on writing
    if len(data) > limit:
        raise TooLarge(errno.EFBIG, f"over {limit:,} bytes", str(rel))
    return data


def part(folder, rel, at, n):
    """(the regular file's size, at most n of its bytes from `at` on)."""
    with regular(folder, rel) as f:
        size = os.fstat(f.fileno()).st_size
        f.seek(at)
        return size, f.read(n)


def read_json(folder, rel):
    """The file's JSON; ValueError when it is not JSON. Half a character of two, which no file or message can hold,
    reads as "?"."""
    try:
        return json.loads(json.dumps(json.loads(read(folder, rel, JSON_MAX)), ensure_ascii=False).encode("utf-8", "replace"))
    except RecursionError:
        raise ValueError("nested too deep") from None


def write(folder, rel, data, private=False):
    """The file whole, in place of whatever has its name; the directories above it are made. private: for its owner only."""
    dirs, name = split(rel)
    os.makedirs(folder, exist_ok=True)
    with opened(folder, dirs, make=True, mode=0o700 if private else 0o777) as d:
        tmp = f".{name}.{secrets.token_hex(8)}"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600 if private else 0o666, dir_fd=d)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(tmp, name, src_dir_fd=d, dst_dir_fd=d)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp, dir_fd=d)
            raise


def remove(folder, rel):
    """Whether the file is gone now, or is none of ours: not there, or behind a link."""
    dirs, name = split(rel)
    try:
        with opened(folder, dirs) as d:
            os.unlink(name, dir_fd=d)
    except OSError as e:
        return e.errno in (errno.ENOENT, errno.ENOTDIR, errno.ELOOP)
    return True

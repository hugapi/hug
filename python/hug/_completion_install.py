"""Install generated completions into user autoload directories on POSIX."""

import os
import re
import secrets
import stat
from contextlib import contextmanager
from pathlib import Path


def _destination(shell, program):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", program):
        raise ValueError("Choose a simple installed command name for completion.")
    if shell == "bash":
        override = os.environ.get("BASH_COMPLETION_USER_DIR", "")
        if override:
            base = Path(override.split(":", 1)[0])
        else:
            base = _root("XDG_DATA_HOME", ".local/share") / "bash-completion"
        name = program
        base /= "completions"
    elif shell == "fish":
        base = _root("XDG_CONFIG_HOME", ".config") / "fish"
        base /= "completions"
        name = f"{program}.fish"
    elif shell == "zsh":
        base = Path(os.environ.get("HOME", "")) / ".zfunc"
        # Namespace autoload files and refuse collisions between commands
        # that share a generated function name (e.g. a-b and a.b).
        name = "_hug-" + _identifier(program)
    elif shell == "powershell":
        base = Path(os.environ.get("HOME", "")) / ".config/powershell/completions"
        name = f"{program}.ps1"
    else:
        raise ValueError("Choose bash, fish, zsh or powershell to install completion.")
    if base.anchor != "/" or ".." in base.parts or not str(base).isprintable():
        raise ValueError(
            "Use an absolute completion directory without '..' or controls."
        )
    return base / name


def _identifier(program):
    return program.replace("-", "_").replace(".", "_")


def activation(shell, path):
    if shell == "bash":
        return "Restart your shell with bash-completion enabled."
    if shell == "zsh":
        return (
            'In .zshrc, add fpath+=("$HOME/.zfunc") before compinit. '
            "If needed, enable completion with autoload -Uz compinit && compinit. "
            "Restart your shell."
        )
    if shell == "powershell":
        return (
            "To enable it, add this line to $PROFILE and restart your shell:\n"
            f'. "$HOME/.config/powershell/completions/{path.name}"'
        )
    return "Restart your shell."


def _root(key, fallback):
    configured = os.environ.get(key)
    if configured:
        return Path(configured)
    return Path(os.environ.get("HOME", "")) / fallback


@contextmanager
def _directory(path):
    # Keep each parent pinned while opening its child. A sticky directory
    # such as /tmp is safe as an ancestor, never as the autoload directory.
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open("/", flags)
    try:
        for part in path.parts[1:]:
            try:
                os.mkdir(part, 0o700, dir_fd=fd)
            except FileExistsError:
                pass
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
            info = os.fstat(fd)
            if info.st_uid not in (0, os.geteuid()) or (
                info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX
            ):
                raise ValueError("Choose a completion path protected from other users.")
        if info.st_uid != os.geteuid() or info.st_mode & 0o022:
            raise ValueError("Choose a private, user-owned completion directory.")
        yield fd
    finally:
        os.close(fd)


def _matches(parent, name, content):
    info = os.stat(name, dir_fd=parent, follow_symlinks=False)
    if not stat.S_ISREG(info.st_mode) or info.st_size != len(content):
        return False
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    with os.fdopen(fd, "rb") as existing:
        info = os.fstat(fd)
        return (
            stat.S_ISREG(info.st_mode)
            and info.st_uid == os.geteuid()
            and not info.st_mode & 0o022
            and existing.read(len(content) + 1) == content
        )


def install(shell: str, program: str, script: str) -> Path:
    """Publish only a complete new script. An identical installation is a no-op."""
    if os.name != "posix":
        raise ValueError(
            "Completion installation requires POSIX. Use --completion instead."
        )
    target = _destination(shell, program)
    if shell == "zsh":
        # compinit reads line one. The first Tab autoloads the file and
        # must also invoke the function that the session export registers.
        script = f'#compdef {program}\n{script}_hug_{_identifier(program)} "$@"\n'
    content = script.encode("utf-8")
    try:
        with _directory(target.parent) as parent:
            if shell == "bash":
                # bash-completion checks the suffixed file first.
                try:
                    os.stat(program + ".bash", dir_fd=parent, follow_symlinks=False)
                except FileNotFoundError:
                    pass
                else:
                    raise ValueError(
                        f"Review the existing completion at {target}.bash."
                    )
            temp = f".hug-{secrets.token_hex(12)}.tmp"
            fd = os.open(
                temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=parent
            )
            try:
                with os.fdopen(fd, "wb") as staged:
                    staged.write(content)
                    staged.flush()
                    os.fsync(fd)
                try:
                    os.link(
                        temp,
                        target.name,
                        src_dir_fd=parent,
                        dst_dir_fd=parent,
                        follow_symlinks=False,
                    )
                except FileExistsError:
                    if not _matches(parent, target.name, content):
                        raise ValueError(
                            f"Review the existing completion at {target}."
                        ) from None
            finally:
                os.unlink(temp, dir_fd=parent)
    except OSError as exc:
        raise ValueError(
            f"Cannot install completion at {target}: {exc.strerror}. "
            "Check directory permissions and avoid symbolic links."
        ) from exc
    return target


def _main(args):
    """Install the launcher adapter without loading a local project."""
    from . import _native

    shell = args[0] if args else os.path.basename(os.environ.get("SHELL", ""))
    if shell in ("pwsh", "pwsh.exe", "powershell.exe"):
        shell = "powershell"
    if len(args) > 1 or shell not in ("bash", "fish", "powershell", "zsh"):
        raise ValueError("Use hug --install-completion [bash|fish|zsh|powershell].")
    script = _native.completion_script(shell, "hug", "null")
    if not script:
        raise ValueError("Cannot generate completion for this shell.")
    path = install(shell, "hug", script.rstrip("\n") + "\n")
    print(f"{shell} completion installed in {path}. {activation(shell, path)}")


if __name__ == "__main__":
    import sys

    try:
        _main(sys.argv[1:])
    except ValueError as error:
        print(error, file=sys.stderr)
        sys.exit(2)

#!/usr/bin/env python3
"""Create an offline admin user on a mounted macOS 27 (Golden Gate) Data volume
and skip Setup Assistant.

Adapted from Litemint09/HaoPatcher-HP-Prodesk-400-G3-Mini/scripts/gg-setup-user.sh,
with support for cloning only the SALTED-SHA512-PBKDF2 password hash from an
existing host user so no plaintext password needs to be typed.
"""
import argparse
import getpass
import hashlib
import os
import plistlib
import secrets
import sys
import uuid
from pathlib import Path


def load_plist(path: Path):
    with open(path, "rb") as f:
        return plistlib.load(f)


def dump_plist(path: Path, data, binary: bool = True):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        plistlib.dump(data, f, fmt=plistlib.FMT_BINARY if binary else plistlib.FMT_XML)


def main():
    if os.geteuid() != 0:
        sys.exit("ERROR: run with sudo.")

    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="/Volumes/macOS - Data", help="Mounted Golden Gate Data volume")
    ap.add_argument("--user", required=True, help="Short username to create")
    ap.add_argument("--realname", default=None, help="Display / real name (defaults to --user)")
    ap.add_argument("--clone-host-user", default=None, help="Clone SALTED-SHA512-PBKDF2 hash from this local macOS user")
    ap.add_argument("--enable-ssh", action="store_true", help="Enable Remote Login (com.openssh.sshd)")
    ap.add_argument("--lang", default="en-US", help="System AppleLanguages entry (default: en-US)")
    ap.add_argument("--locale", default="en_US", help="System AppleLocale entry (default: en_US)")
    args = ap.parse_args()

    data = Path(args.data)
    ds = data / "private/var/db/dslocal/nodes/Default"
    users_dir = ds / "users"
    if not users_dir.is_dir():
        sys.exit(f"ERROR: cannot find dslocal users dir at {users_dir}")

    user = args.user
    realname = args.realname or user

    # Collect existing UIDs and verify user does not already exist
    taken_uids = set()
    for p in users_dir.glob("*.plist"):
        try:
            d = load_plist(p)
        except Exception:
            continue
        if user in d.get("name", []):
            sys.exit(f"ERROR: user '{user}' already exists at {p}")
        for u in d.get("uid", []):
            taken_uids.add(str(u))

    uid = 501
    while str(uid) in taken_uids:
        uid += 1
    gid = 20

    # Prepare SALTED-SHA512-PBKDF2 ShadowHashData
    if args.clone_host_user:
        host_plist = Path(f"/private/var/db/dslocal/nodes/Default/users/{args.clone_host_user}.plist")
        if not host_plist.is_file():
            sys.exit(f"ERROR: host user plist not found: {host_plist}")
        hd = load_plist(host_plist)
        sh_list = hd.get("ShadowHashData", [])
        if not sh_list:
            sys.exit(f"ERROR: host user '{args.clone_host_user}' has no ShadowHashData")
        inner = plistlib.loads(sh_list[0])
        if "SALTED-SHA512-PBKDF2" not in inner:
            sys.exit("ERROR: host user does not have SALTED-SHA512-PBKDF2 hash")
        shadow = plistlib.dumps({"SALTED-SHA512-PBKDF2": inner["SALTED-SHA512-PBKDF2"]}, fmt=plistlib.FMT_BINARY)
        pw_source = f"cloned SALTED-SHA512-PBKDF2 from host user '{args.clone_host_user}'"
    else:
        pw1 = getpass.getpass(f"Password for {user}: ")
        pw2 = getpass.getpass("Confirm password: ")
        if not pw1 or pw1 != pw2:
            sys.exit("ERROR: passwords empty or do not match")
        salt = secrets.token_bytes(32)
        iters = 50000
        entropy = hashlib.pbkdf2_hmac("sha512", pw1.encode(), salt, iters, dklen=128)
        shadow = plistlib.dumps(
            {"SALTED-SHA512-PBKDF2": {"entropy": entropy, "salt": salt, "iterations": iters}},
            fmt=plistlib.FMT_BINARY,
        )
        pw_source = "newly hashed password"

    guid = str(uuid.uuid4()).upper()
    rec = {
        "authentication_authority": [";ShadowHash;HASHLIST:<SALTED-SHA512-PBKDF2>"],
        "generateduid": [guid],
        "gid": [str(gid)],
        "home": [f"/Users/{user}"],
        "name": [user],
        "passwd": ["********"],
        "realname": [realname],
        "shell": ["/bin/zsh"],
        "uid": [str(uid)],
        "ShadowHashData": [shadow],
    }
    upath = users_dir / f"{user}.plist"
    dump_plist(upath, rec, binary=True)
    os.chmod(upath, 0o600)
    os.chown(upath, 0, 0)

    # Grant admin group membership
    gpath = ds / "groups/admin.plist"
    g = load_plist(gpath)
    g.setdefault("users", [])
    g.setdefault("groupmembers", [])
    if user not in g["users"]:
        g["users"].append(user)
    if guid not in g["groupmembers"]:
        g["groupmembers"].append(guid)
    dump_plist(gpath, g, binary=True)
    os.chmod(gpath, 0o600)
    os.chown(gpath, 0, 0)

    # Create home directory skeleton
    home = data / "Users" / user
    for sub in ("", "Desktop", "Documents", "Downloads", "Library", "Library/Preferences"):
        p = home / sub if sub else home
        p.mkdir(parents=True, exist_ok=True)
        os.chmod(p, 0o755)
        os.chown(p, uid, gid)

    # Skip per-user Setup Assistant panes
    sa = {
        "DidSeeAccessibility": True,
        "DidSeeActivationLock": True,
        "DidSeeAppearanceSetup": True,
        "DidSeeApplePaySetup": True,
        "DidSeeAvatarSetup": True,
        "DidSeeCloudSetup": True,
        "DidSeePrivacy": True,
        "DidSeeScreenTime": True,
        "DidSeeSiriSetup": True,
        "DidSeeSyncSetup": True,
        "DidSeeSyncSetup2": True,
        "DidSeeTouchIDSetup": True,
        "DidSeeTrueTone": True,
        "DidSeeIntelligence": True,
        "LastSeenCloudProductVersion": "27.2.1",
        "LastSeenBuddyBuildVersion": "26B131",
    }
    sp = home / "Library/Preferences/com.apple.SetupAssistant.plist"
    dump_plist(sp, sa, binary=False)
    os.chmod(sp, 0o600)
    os.chown(sp, uid, gid)

    # Set system language/locale cleanly so loginwindow uses English
    gp_path = data / "Library/Preferences/.GlobalPreferences.plist"
    gp = load_plist(gp_path) if gp_path.exists() else {}
    gp.setdefault("AppleLanguages", [args.lang])
    gp.setdefault("AppleLocale", args.locale)
    dump_plist(gp_path, gp, binary=True)
    os.chmod(gp_path, 0o644)
    os.chown(gp_path, 0, 0)

    # Mark system Setup Assistant done
    done = data / "private/var/db/.AppleSetupDone"
    done.touch()
    os.chmod(done, 0o644)
    os.chown(done, 0, 0)

    # Optional Remote Login (SSH)
    if args.enable_ssh:
        dp = data / "private/var/db/com.apple.xpc.launchd/disabled.plist"
        d = load_plist(dp) if dp.exists() else {}
        d["com.openssh.sshd"] = False
        dump_plist(dp, d, binary=True)
        os.chmod(dp, 0o644)
        os.chown(dp, 0, 0)

    print(f"Created admin user '{user}' (uid={uid}, gid={gid}, {pw_source}).")
    print(f"Marked {done} and skipped per-user Setup Assistant panes.")
    if args.enable_ssh:
        print("Enabled Remote Login (com.openssh.sshd).")


if __name__ == "__main__":
    main()

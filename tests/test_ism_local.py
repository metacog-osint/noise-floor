"""collectors/ism_local.py: commits made in the data repo's clone carry the no-reply address, whatever address the
machine's global git config holds, and the setting lasts for the other scripts that commit in the same clone.
Runs offline against a temporary repository. Run as a plain script: python tests/test_ism_local.py"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAILBOX = "someone@mailbox.example"


def run_git(cwd, *args):
    return subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, check=True).stdout.strip()


def main():
    with tempfile.TemporaryDirectory(prefix="ism-local-test-") as tmp:
        # a global config with a mailbox address, as on a developer machine
        glob = os.path.join(tmp, "gitconfig")
        with open(glob, "w", encoding="utf-8") as f:
            f.write(f"[user]\n\tname = Test\n\temail = {MAILBOX}\n")
        os.environ["GIT_CONFIG_GLOBAL"] = glob
        os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
        for k in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL", "EMAIL", "NF_GIT_EMAIL"):
            os.environ.pop(k, None)
        clone = os.path.join(tmp, "clone")
        os.makedirs(os.path.join(clone, "ism"))
        os.environ["NF_ISM_DIR"] = clone
        sys.path.insert(0, os.path.join(ROOT, "collectors"))
        import ism_local as L

        assert L.CLONE == clone, L.CLONE
        assert L.COMMIT_EMAIL.endswith("@users.noreply.github.com"), L.COMMIT_EMAIL
        run_git(clone, "init", "-q")

        def commit_file(name, how):
            with open(os.path.join(clone, "ism", name), "w", encoding="utf-8") as f:
                f.write("x\n")
            how()
            return run_git(clone, "log", "-1", "--format=%ae|%ce")

        # without the setting, a commit in the clone carries the global mailbox address
        got = commit_file("a.csv", lambda: L.commit("ism: a (local)"))
        assert got == f"{MAILBOX}|{MAILBOX}", got

        L.set_identity()
        assert run_git(clone, "config", "--local", "--get", "user.email") == L.COMMIT_EMAIL
        got = commit_file("b.csv", lambda: L.commit("ism: b (local)"))
        assert got == f"{L.COMMIT_EMAIL}|{L.COMMIT_EMAIL}", got

        # a commit by another script in the same clone (plain git, as tools/notice_capture.py runs it) uses it too
        got = commit_file("c.csv", lambda: (run_git(clone, "add", "ism"),
                                             run_git(clone, "commit", "--quiet", "-m", "notices: c (local)")))
        assert got == f"{L.COMMIT_EMAIL}|{L.COMMIT_EMAIL}", got

        # a clone whose own config was changed is put back on the next run; a second call changes nothing
        run_git(clone, "config", "--local", "user.email", MAILBOX)
        L.set_identity()
        L.set_identity()
        assert run_git(clone, "config", "--local", "--get-all", "user.email") == L.COMMIT_EMAIL

        # main() sets the identity before its first commit: every path to sync() runs set_identity() first
        src = open(os.path.join(ROOT, "collectors", "ism_local.py"), encoding="utf-8").read()
        body = src[src.index("def main():"):]
        assert 0 < body.index("set_identity()") < body.index("sync()"), "main() must set the identity before sync()"
    print("test_ism_local: ok")


if __name__ == "__main__":
    main()

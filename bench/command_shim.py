"""Time dispatch through the launcher each CLI created, excluding setup."""

from workloads import NODE, OLD_NODE, script


def environment(env, family):
    # Each side must own its fixture. Do not request shared storage or an
    # override of the native shim path, even for this temporary project.
    env.pop("MISE_SHIMS_DIR", None)
    env.pop("MISEBLOOD_SHIMS_DIR", None)
    if family == "miseblood":
        env.pop("MISE_DATA_DIR")
    elif family == "mise":
        env.pop("MISEBLOOD_DATA_DIR")
    else:
        raise ValueError("unknown shim owner")
    return env


def payload(version):
    return (
        "#!/bin/sh\n"
        f"printf '%s:%s:%s\\n' '{version}' \"$BENCH_SCOPE\" \"$#\"\n"
        'for word in "$@"; do printf \'<%s>\\n\' "$word"; done\n'
    )


def inspect_launcher(shim, binary, family):
    if family == "mise":
        if not shim.is_symlink() or not shim.samefile(binary):
            raise ValueError("expected a link to the Rust CLI")
    elif (
        family != "miseblood"
        or shim.is_symlink()
        or not shim.is_file()
        or shim.read_bytes() != f"#!{binary.resolve()} --_shim\n".encode()
    ):
        raise ValueError("expected a native dispatcher script")


def verify(stdout, stderr, expected_version):
    if stderr or stdout != f"{expected_version}:bench:3\n<--version>\n<a b>\n<>\n":
        raise ValueError(
            "incorrect shim version, environment, arguments or diagnostics"
        )


def measure(binary, case, fixture, run, *, rss=False, preflight=False):
    store = fixture.root / "data"
    target = store / "shims" / case.args[0]
    config = fixture.project / "mise.toml"
    if preflight:
        store.chmod(0o700)
        for version in (NODE, OLD_NODE):
            script(fixture.install.parent / version / "bin/node", payload(version))
        config.write_text('[tools]\nnode="26"\n[env]\nBENCH_SCOPE="bench"\n')
        out, err, _ = run(binary, ("reshim",), fixture)
        expected = "created node\n" if fixture.shim_owner == "miseblood" else ""
        if out != expected or err:
            raise ValueError("unexpected diagnostics during launcher creation")
        inspect_launcher(target, binary, fixture.shim_owner)
        # Change the selection without regenerating the launcher. This rules
        # out static links to a single version of the stand-in.
        config.write_text('[tools]\nnode="24"\n[env]\nBENCH_SCOPE="bench"\n')
        out, err, _ = run(target, case.args[1:], fixture)
        verify(out, err, OLD_NODE)
        config.write_text('[tools]\nnode="26"\n[env]\nBENCH_SCOPE="bench"\n')
    inspect_launcher(target, binary, fixture.shim_owner)
    out, err, sample = run(target, case.args[1:], fixture, rss=rss)
    verify(out, err, NODE)
    inspect_launcher(target, binary, fixture.shim_owner)
    return sample

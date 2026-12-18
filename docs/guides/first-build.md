# Your first launcher ISO

Start offline with Rocky Linux 9.8 for ppc64le POWER9. Choose **interactive** to answer
Anaconda yourself or **operator** to supply your own Kickstart. Both use the same release
files. For other distributions see [Fedora](fedora.md), [RHEL](rhel.md),
[Ubuntu](ubuntu.md) and [openSUSE](opensuse.md).

## Try the inputs offline

Provision the CLI before going offline. Initial setup may download Python and development
tools. Use the same version throughout. Replace `iso-chain` in the examples according to your setup.

- For the [installed CLI](../../README.md#install), use `"$HOME/iso-chain/bin/iso-chain"`.
- For a checkout, run `just setup` and set `repo=$PWD` at its root. Use
  `"$repo/.venv/bin/python" "$repo/scripts/iso_chain.py"`.

Start in a private terminal. Run one command at a time and stop on any error. Use a new
directory under your home directory. If `iso-build` exists, choose a fresh name and
substitute it in the linked recipes too.

```sh
umask 077
set -C
mkdir "$HOME/iso-build"
cd "$HOME/iso-build"
iso-chain catalog --distro rocky --release 9.8 --format json
iso-chain export-template --distro rocky --release 9.8 --mode interactive --output interactive
iso-chain validate-config --config interactive/config.json
iso-chain export-template --distro rocky --release 9.8 --mode operator --output operator
iso-chain validate-config --config operator/config.json
```

**You can stop here.** Validation checks structure and rendering. The settings, pins and
operator answer are synthetic. It has checked neither the separate Kickstart file nor any
remote content. Never build from these examples unchanged.

## Replace the inputs

1. Check the [host prerequisites](../../README.md#host-and-task-prerequisites).
   Release downloads begin with [Verify the release](rocky.md#verify-the-release). Check the
   Rocky 2022 key fingerprint and signed checksum before trusting the boot ISO digest.
   On macOS, run `just build-image` with Podman or Docker from the checkout before
   extracting the ISO. Use the checkout for [Prepare the profile](rocky.md#prepare-the-profile)
   (installed Linux users can substitute `iso-chain` for `scripts/iso_chain.py`).
   Use the verified digest and matching BaseOS metadata. On macOS use the checkout build
   image as linked there. Preparation writes `rocky-prepared/profile.json` under
   `$HOME/iso-build`. It does not create a mirror.
2. Run `cd "$HOME/iso-build"`. Read the chosen export's `README.txt`. In its
   `config.json`, replace `lpar`, the exact NIC MAC, static IPv4 address and prefix,
   routes, DNS and `source`. For the linked paths use `https://download.rockylinux.org`
   or a matching origin serving [BaseOS and AppStream](rocky.md#source-tree-and-smoke-stop-point)
   without redirects. Leave `profiles` and `selected_profile` untouched.
3. For operator mode replace `operator/operator.ks` with your reviewed UTF-8 Kickstart.
   It controls accounts, partitioning, networking and boot. Review it separately before
   use. [Composition checks](building-media.md#assemble-an-operator-profile) cannot
   establish installer correctness.

## Save a manifest

Choose **one** route. Reuse the prepared directory for both modes if the release inputs
are unchanged. Keep all files private.

### Guided

```sh
umask 077
set -C
iso-chain wizard >media-result.json
```

At the prompts enter these lines for interactive installation.

```text
rocky
9.8
interactive
interactive/config.json
rocky-prepared/profile.json
guided-interactive.json
```

For operator installation enter these instead.

```text
rocky
9.8
operator
operator/config.json
rocky-prepared/profile.json
operator/operator.ks
guided-operator.json
```

Press Enter at the builder prompt to check the source first. The manifest is saved and
the result file stays empty. If you already verified these inputs and prepared the
launcher below, you can choose `direct` or `container` here. Enter the GRUB module
directory for direct only, then the launcher kernel, initramfs, prepared directory and
new ISO path shown below, one per line. Only the literal `yes` launches the builder.
Use a fresh redirected result path each time.

### Scripted

Run the command for the chosen mode. With identical inputs it saves the same canonical
v4 bytes as the wizard.

```sh
iso-chain assemble --distro rocky --release 9.8 --mode interactive \
  --settings interactive/config.json --profile rocky-prepared/profile.json \
  --output interactive.json --json
```

```sh
iso-chain assemble --distro rocky --release 9.8 --mode operator \
  --settings operator/config.json --profile rocky-prepared/profile.json \
  --answer operator/operator.ks --output operator.json --json
```

On validation error (exit 2), check mode, paths and settings. For edited profile fields,
export again to a new directory and reapply only your settings. Only operator mode takes
an answer. After interruption or a build failure check for completed outputs before
retrying. Reuse a saved manifest if inputs still match. Always choose fresh destinations.

## Check the source and optionally build

Replace `interactive.json` below with your saved filename (for example,
`guided-operator.json`). This step **downloads** and checks the pinned
files. It cannot verify the whole repository or prove an installation.

```sh
manifest=interactive.json
iso-chain validate-external-source --config "$manifest" --json >source-check.json
```

Stop on mismatch and check the origin, paths and release metadata. For a build, prepare
or reuse a [matching launcher pair](building-media.md#building-the-launcher-initramfs-on-macos)
under `$HOME/iso-build/launcher`. Direct dracut preparation requires ppc64le Linux.
Elsewhere use a checkout and the emulated container recipe (verified on macOS arm64).
Return to `$HOME/iso-build`. Choose one build only if authorized.

On x86_64 Linux with GRUB, xorriso and PowerPC binutils, adjust the module path as needed.

```sh
iso-chain build --config "$manifest" --grub-modules /usr/lib/grub/powerpc-ieee1275 \
  --kernel launcher/vmlinuz --initramfs launcher/initramfs.img \
  --profiles rocky-prepared --output launcher.iso >build-result.json
```

On macOS reuse the checkout image and engine from source preparation. The wheel
cannot run either container command. Check
[mount visibility](building-media.md#building-the-launcher-iso-on-macos) before building.
The wizard uses the default engine. For a custom [SELinux wrapper](building-media.md#selinux-enforcing-hosts)
use `container-build --engine` with its path. Back in the private directory run

```sh
iso-chain container-build --config "$manifest" --kernel launcher/vmlinuz \
  --initramfs launcher/initramfs.img --profiles rocky-prepared \
  --output launcher.iso >build-result.json
```

Keep the ISO and its `iso-chain-media-v1` result private. A build proves no boot.
[Linux QEMU evidence](verification.md#installer-smoke-proof) is a separate task.
Stop interactive Rocky at Installation Destination. Native PowerVM runs need separate approval.

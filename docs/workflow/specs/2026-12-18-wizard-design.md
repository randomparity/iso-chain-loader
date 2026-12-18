# Guided assembly and optional ISO build

## Problem and scope

For #226, add a flagless wizard to the checkout and wheel. Guide the same single-system
inputs as assemble. Leave scripts, preset and target publication, acquisition, trust,
disk policy and live operations on their existing paths. No new format or dependency.

## Success

List catalog choices on stderr. Read distro, release, mode, edited settings path, prepared
profile path, operator answer path only in operator mode, and new manifest path. Require
nonempty bounded lines. Use installer_choices and assemble, returning its published bytes
internally. Report only the validated choice and save status. Offer direct or checkout-only
container build, default skip. Collect direct GRUB modules if applicable, launcher kernel,
initramfs, prepared directory and new ISO path. Explain tools and prebuilt image. Only
literal yes at final confirmation launches the selected existing command once via the same
Python and script, with explicit paths, no publication and no stdin. Forward its private
media JSON on stdout to an operator-protected redirect, refusing a terminal before launch.

## Failure model

On Linux x86_64 and macOS arm64 targeting POWER9, stop on EOF or interrupt (130), skip
on empty builder or unconfirmed build (0), reject invalid inputs/tools (2), report I/O
errors (1), and preserve positive child exits and map signals to 128 plus signal. Keep
a completed manifest on later failure. No rollback of published media or claim of boot.
Use existing child verification of artifact files and container image after confirmation.

### Threat model

Treat prompted values, answers and file content as private and untrusted. Bound lines and
delegate strict parsing, permissions and no-replace publication. Use fixed diagnostics,
suppress child stderr and never interpolate shell text. Use trusted private directories
and tools, a private terminal and umask 077. Compare saved file to assembled bytes before
launch and give the child a private temporary copy beside it, preventing a later saved-file
edit from changing the build. Clean up on handled exits. Host compromise, malicious local
peers with the same permissions, forced termination and terminal echo are outside scope.

## Validation

Test all twelve canonical outputs against assemble, invalid and interrupted input, build
decline, missing tools, installed limitations, changed manifest, one child per confirmed
route, private streams and child outcome. Exercise a real CLI with synthetic inputs.

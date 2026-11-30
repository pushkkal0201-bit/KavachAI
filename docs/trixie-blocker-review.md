# Trixie blocker review

Foundation run 46367170312 reported 53 HIGH binary-package findings across 13
Debian CVEs for image ID
`sha256:27de52a320659ded3592bf51f8b9418b134fcdb37df05f7b825f851af4b58eaf`.
The runtime inventory confirmed every listed binary and version. Trivy
listed zero fixed versions. Debian's tracker reported all 13 advisories
open for Trixie with no fixed release version on 30 November 2026. A
Debian urgency or update-policy note and the Trivy severity are distinct
inputs. The 53 findings remain release blockers.
[Foundation scan](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46367170312)
· [Debian tracker data](https://security-tracker.debian.org/tracker/data/json)

In the table, each listed binary and CVE pair is one scanner finding.
Numbers in parentheses are zero-based layer indexes from Trivy.

| Advisory | Debian source | Installed binaries, versions and layers | Debian update note |
| --- | --- | --- | --- |
| [CVE-2025-69720](https://security-tracker.debian.org/tracker/CVE-2025-69720) | `ncurses` | `libncursesw6` `6.5+20250216-2` (2); `libtinfo6` `6.5+20250216-2` (0); `ncurses-base` `6.5+20250216-2` (0); `ncurses-bin` `6.5+20250216-2` (0) | Minor issue |
| [CVE-2026-107494](https://security-tracker.debian.org/tracker/CVE-2026-107494) | `openssl` | `libssl3t64` `3.5.9-1~deb13u1` (0); `openssl` `3.5.9-1~deb13u1` (1); `openssl-provider-legacy` `3.5.9-1~deb13u1` (0) | Fix along with future update |
| [CVE-2026-119373](https://security-tracker.debian.org/tracker/CVE-2026-119373) | `sqlite3` | `libsqlite3-0` `3.46.1-7+deb13u2` (0) | Minor issue |
| [CVE-2026-119374](https://security-tracker.debian.org/tracker/CVE-2026-119374) | `sqlite3` | `libsqlite3-0` `3.46.1-7+deb13u2` (0) | Minor issue |
| [CVE-2026-119379](https://security-tracker.debian.org/tracker/CVE-2026-119379) | `sqlite3` | `libsqlite3-0` `3.46.1-7+deb13u2` (0) | Minor issue |
| [CVE-2026-124709](https://security-tracker.debian.org/tracker/CVE-2026-124709) | `openssl` | `libssl3t64` `3.5.9-1~deb13u1` (0); `openssl` `3.5.9-1~deb13u1` (1); `openssl-provider-legacy` `3.5.9-1~deb13u1` (0) | Fix along with future update |
| [CVE-2026-16742](https://security-tracker.debian.org/tracker/CVE-2026-16742) | `systemd` | `libsystemd0` `257.13-1~deb13u1` (0); `libudev1` `257.13-1~deb13u1` (0) | Minor issue |
| [CVE-2026-54369](https://security-tracker.debian.org/tracker/CVE-2026-54369) | `acl` | `libacl1` `2.3.2-2+b1` (0) | Will be fixed first in unstable, then point release update; not to be backported by individual patches |
| [CVE-2026-76642](https://security-tracker.debian.org/tracker/CVE-2026-76642) | `util-linux` | `bsdutils` `1:2.41.5-0+deb13u1` (0); `libblkid1` `2.41.5-0+deb13u1` (0); `liblastlog2-2` `2.41.5-0+deb13u1` (0); `libmount1` `2.41.5-0+deb13u1` (0); `libsmartcols1` `2.41.5-0+deb13u1` (0); `libuuid1` `2.41.5-0+deb13u1` (0); `login` `1:4.16.0-2+really2.41.5-0+deb13u1` (0); `mount` `2.41.5-0+deb13u1` (0); `util-linux` `2.41.5-0+deb13u1` (0) | Minor issue |
| [CVE-2026-78408](https://security-tracker.debian.org/tracker/CVE-2026-78408) | `util-linux` | `bsdutils` `1:2.41.5-0+deb13u1` (0); `libblkid1` `2.41.5-0+deb13u1` (0); `liblastlog2-2` `2.41.5-0+deb13u1` (0); `libmount1` `2.41.5-0+deb13u1` (0); `libsmartcols1` `2.41.5-0+deb13u1` (0); `libuuid1` `2.41.5-0+deb13u1` (0); `login` `1:4.16.0-2+really2.41.5-0+deb13u1` (0); `mount` `2.41.5-0+deb13u1` (0); `util-linux` `2.41.5-0+deb13u1` (0) | Minor issue |
| [CVE-2026-78409](https://security-tracker.debian.org/tracker/CVE-2026-78409) | `util-linux` | `bsdutils` `1:2.41.5-0+deb13u1` (0); `libblkid1` `2.41.5-0+deb13u1` (0); `liblastlog2-2` `2.41.5-0+deb13u1` (0); `libmount1` `2.41.5-0+deb13u1` (0); `libsmartcols1` `2.41.5-0+deb13u1` (0); `libuuid1` `2.41.5-0+deb13u1` (0); `login` `1:4.16.0-2+really2.41.5-0+deb13u1` (0); `mount` `2.41.5-0+deb13u1` (0); `util-linux` `2.41.5-0+deb13u1` (0) | Minor issue |
| [CVE-2026-78410](https://security-tracker.debian.org/tracker/CVE-2026-78410) | `util-linux` | `bsdutils` `1:2.41.5-0+deb13u1` (0); `libblkid1` `2.41.5-0+deb13u1` (0); `liblastlog2-2` `2.41.5-0+deb13u1` (0); `libmount1` `2.41.5-0+deb13u1` (0); `libsmartcols1` `2.41.5-0+deb13u1` (0); `libuuid1` `2.41.5-0+deb13u1` (0); `login` `1:4.16.0-2+really2.41.5-0+deb13u1` (0); `mount` `2.41.5-0+deb13u1` (0); `util-linux` `2.41.5-0+deb13u1` (0) | Minor issue |
| [CVE-2026-9538](https://security-tracker.debian.org/tracker/CVE-2026-9538) | `perl` | `perl-base` `5.40.1-6+deb13u1` (0) | Minor issue; wait for regressions upstream sorted out |

## Runtime relationships and remediation

- **OpenSSL and SQLite.** The Python service uses TLS-capable clients and
  SQLite is a supported and default database profile. Retain both runtime
  capabilities when testing a candidate. Validate linked library versions,
  TLS and database operations against the exact scanned image before
  accepting a substitution. Debian has no fixed Trixie version for the
  five relevant advisories.
- **util-linux, systemd and libacl.** The affected runtime includes
  base-image utilities and shared libraries. The API is started as a
  non-root process and does not launch a systemd service. This evidence
  establishes deployment structure. Individual affected code paths and
  dependency reachability require image-level tracing. A minimal base
  must preserve Python, migrations, SQLite and PostgreSQL clients, and
  read-only and dropped-capability startup.
- **ncurses and Perl.** These are installed in the scanned runtime. The
  application has no direct terminal UI or Perl invocation. The pinned
  image and package dependency closure determine whether removal is
  feasible. Review package and library dependencies in a candidate image
  and rescan it before treating any entries as remediated.
- **Verification constraints.** CI produced Trivy and CycloneDX evidence.
  Direct GitHub CLI downloads returned HTTP 403. The GitHub connector
  recovered the full subsequent CI artifact, including raw scan, SBOM,
  package inventory and build metadata. The comparison job also
  exposed the individual blocker rows. A local
  rebuild with the configured PyPI CA passed dependency installation
  and exhausted the container storage during the final filesystem copy.
  No minimal-runtime candidate or individual patch was cleared in this
  review.


The recovered [Trixie artifact](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46368024350/artifacts/15352928113)
also provides Trivy package dependency edges. The recorded graph includes
`liblastlog2-2` → `libsqlite3-0`, `libmount1` → `libblkid1`,
`passwd` → `libacl1`, and `libreadline8t64` → `libtinfo6`.
The graph records both `apt` and `libapt-pkg7.0` depending on
`libssl3t64` and `libsystemd0`. `libssl3t64` and
`openssl-provider-legacy` depend on each other in the recorded inventory.
Package graph evidence is useful for candidate design. It does not
establish whether native Python extensions or other runtime executables
load a library at runtime.

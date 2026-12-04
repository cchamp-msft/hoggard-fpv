# Contributing

Thanks for flying it and wanting to improve it. This is a small hobby project with one maintainer, so here is how
changes get in.

## Before you start

- Set up Git LFS and pull the large files. Read [AGENTS.md § 1](AGENTS.md#1-get-the-large-files-first-git-lfs);
  without it, nothing builds.
- For anything bigger than a tweak, open an issue first: a new area, a pipeline change, new props. The maintainer
  usually has newer local builds (and new footage) than what's pushed, so a quick check avoids work that clashes.

## Making a change

1. Fork the repo and create a branch from `main` (`git switch -c better-benches`).
2. Make the change. Run the build sequence in [AGENTS.md § 3](AGENTS.md#3-build-and-verify) through to
   `export done`, and fly the result in The Zone FPV.
3. Commit the sources only: scripts, layout, new props or textures (LFS tracks them automatically). Don't commit
   `build/`, `work/` intermediates, footage, or rebuilt `maps/` files unless you're asked to.
4. Push to your fork and open a pull request against `main`.

## What to put in the pull request

- **What and why:** e.g. "moved the bridge-courtyard trees 2 m east to match the sketch", or "new rule drops
  scan sheets under the walkway roof".
- **How you checked it:** which build steps you ran, plus a screenshot or short clip from the game (or a Blender
  render) of the area, before and after.
- **New assets:** where each came from and its license. Generated props: say which tool made them. Third-party
  models or data must allow non-commercial redistribution with credit. Add them to `NOTICE.md`.
- **Footage or measurements** you used, described rather than attached. Don't upload raw video with people in it.

## How pull requests are evaluated

- There is no CI yet. If CI is added later, it must be green before a PR is considered.
- The maintainer's local build often runs ahead of `main`, so a PR may be:
  - **merged as is**, when it applies cleanly and builds;
  - **partly included**: the useful pieces cherry-picked or re-applied by hand on top of newer local work
    (you're credited with a `Co-authored-by:` trailer);
  - **closed** with a note, if it conflicts with a direction already underway.
- Shipped maps in `maps/` are rebuilt and verified by the maintainer, so a merged change shows up in the next
  published map.

## License

By contributing, you agree your contribution is licensed under the same license as the path it touches:
- MIT for code in `scripts/`;
- CC BY-NC 4.0 for everything else.

See [NOTICE.md](NOTICE.md).

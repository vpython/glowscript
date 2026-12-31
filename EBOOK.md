# glow.3.2.min.js for e-book readers

This branch records how one build of `glow.3.2.min.js` was made, for exported programs inside e-books. It is not part of the site and should not be merged into master.

Some e-book readers serve pages as XHTML (`application/xhtml+xml`). There, the original library stopped with "The provided markup is invalid XML" while it set up a program's controls.

## What is in it

1. The library as of 2025-03-29 (6a69ab1), the version the book's programs were exported with.
2. Long titles and captions wrap, and a slider's handle says when it is disabled. These edits had been made by hand in the copy one reader uses; building this step gives that copy byte for byte.
3. On XHTML pages, text that a program shows is read as HTML, and controls are no longer created disabled. Choice boxes stay wide enough for their choices.

Later library changes are left out on purpose. The same fixes for the current library are in pull requests 253 and 254.

## Rebuild it

With Docker running, from a checkout of master:

    ./build_docker.sh /path/to/this/branch /tmp/out

The result is `/tmp/out/src/package/glow.3.2.min.js`. It should match `package/glow.3.2.min.js` here:

    sha256 59d893b9f456c7fc77dddabffb8b4643da7109c0ed9e82fbe5c5546178859074

## Testing, 2026-12-31

72 exported programs from the current e-book ran the same on XHTML pages as on ordinary HTML pages, in Chromium and WebKit, and so did the exports from April 2025. Five also showed all their controls inside an e-book reader that serves XHTML. Not tested in Firefox or with a screen reader.

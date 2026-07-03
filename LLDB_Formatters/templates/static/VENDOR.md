# Vendored JavaScript Libraries

The webview templates inline every asset (strict self-containment: generated
HTML documents must work without network access), so these third-party bundles
are vendored here rather than fetched from a CDN.

Only `d3.min.js` and `elk.bundled.js` are vendored; every other `.js` file in
this directory is hand-written project code covered by `just js`.

| File             | Library | Version                       | SHA-256                                                            |
| :--------------- | :------ | :---------------------------- | :----------------------------------------------------------------- |
| `d3.min.js`      | D3      | 7.9.0 (banner in file)        | `f2094bbf6141b359722c4fe454eb6c4b0f0e42cc10cc7af921fc158fceb86539` |
| `elk.bundled.js` | elkjs   | unknown (no marker in bundle) | `0a0eb334eed86435eb795648e5eb749947127174bdc988ae05c0cf2b04c20e99` |

## Updating

- **d3**: download `https://d3js.org/d3.v7.min.js` (or the `d3` npm package's
  `dist/d3.min.js`), replace the file, update the version and hash above.
- **elkjs**: install the `elkjs` npm package and copy `lib/elk.bundled.js`,
  replace the file, record the package version and new hash above. The current
  bundle predates this file and its exact version could not be recovered;
  record it on the next update.

After any update run `just js` (the smoke test executes an actual ELK layout
and d3-independent scene builds) and open one visualizer of each kind through
LLDB before committing.

Verify hashes with:

```sh
shasum -a 256 d3.min.js elk.bundled.js
```

# Reference guide HTML

Read this only for a guide of `--kind reference`.

## The allowlist

The page keeps only this allowlist and drops the rest:

- Elements: text structure (`p`, `div`, `span`, `h1` to `h6`, lists, `pre`, `code`, `details`),
  inline marks, tables, and SVG shapes (`svg`, `g`, `path`, `rect`, `circle`, `line`, `polyline`,
  `polygon`, `text`, `defs`, `marker`, gradients, `use`). Any other element goes with its content.
- Attributes: layout and presentation attributes, `class`, `title`, `id`, `style`. A value with a
  backslash or `/*` goes, and so does any function except `url()`, `rgb()`, `rgba()`, `hsl()`,
  `hsla()`, and the SVG transform functions in `transform`.
- `url()` stays for a `#id` in the guide or an `https:` host on the config list `domains`. claude.ai
  blocks images from every outside host, so draw with inline SVG and `url(#id)`.
- `style` keeps only `color`, `background-color`, `border` and its parts, `margin`, `padding`,
  `width`, `height`, `max-width`, `min-width`, `font-size`, `font-weight`, `font-style`,
  `text-align`, `text-decoration`, `vertical-align`, `white-space`, `line-height`, `fill`,
  `stroke`, `stroke-width` and `display`, with plain values: no quotes, and no function except
  `rgb()`, `rgba()`, `hsl()`, `hsla()`.
- Links: `href` on `a` only, for a `#` target or an `https:` host on the config list `link_hosts`, the
  list that card links use. A relative target, an `http:` target, `//host` and any other host lose the
  link and the page shows its text; `guide` scans the `a` tags and refuses a guide with such a link, naming it; the page stays the authority, and a link with a backslash is refused too. Elsewhere, such as
  on `use`, only a `#` target or a host on `domains`. Ids get the prefix `ref-`.
- A wide table scrolls in its own box. Use colours that read on light and dark, or `currentColor`.

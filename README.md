# Dfs — Dress for Success

The idea and interface behind Dress for Success: a small, fast static
website.

## Overview

Dfs is a static site — plain HTML, CSS, and assets with no server-side
runtime. The goal is a site that loads instantly, works everywhere, and is
trivial to host: any static file server can serve it.

The site itself is intentionally simple; hosting and deployment are handled
separately and are not part of this repository.

## Repository layout

```
.
├── public/       # The site: static files, index.html at the root
└── README.md
```

## Local preview

Any static file server works. From this directory:

```bash
cd public
python3 -m http.server 8080
```

Then open <http://localhost:8080>.

## Contributing

Content lives in `public/` as plain files. Keep the site static: no build
step, no runtime dependencies, no server-side code.

## License

License to be announced before any public release.

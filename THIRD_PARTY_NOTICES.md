# Third-party notices

Aegis Guard's own code is released under the [MIT License](LICENSE). This file records the third-party material that is **contained in this repository** and the notices its licenses require, and summarizes what is only **installed from package registries**.

## Material contained in this repository

### AgentDojo (MIT)

The banking simulation, its tool and task definitions, and its graders come from [AgentDojo](https://github.com/ethz-spylab/agentdojo), installed as a dependency (`agentdojo==0.1.35`). Two files in `docs/environment/` (`banking-tools.json`, `banking-environment-schema.json`) are tool and schema descriptions derived from it, and `benchmarks/` contains results produced by running its banking suite. Its license notice follows.

```
MIT License

Copyright (c) 2024 Edoardo Debenedetti, Jie Zhang, Mislav Balunovic, Luca Beurer-Kellner, Marc Fischer, and Florian Tramèr

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### shadcn/ui component pattern (MIT)

`frontend/components.json` and the two components in `frontend/src/components/ui/` (`button.tsx`, `collapsible.tsx`) follow the [shadcn/ui](https://github.com/shadcn-ui/ui) component pattern, built on Radix UI primitives. shadcn/ui's license notice follows.

```
MIT License

Copyright (c) 2023 shadcn

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### Artwork

The overview artwork (`frontend/public/hero-shield-rings.png`, drawn from the source file `docs/design/hero-shield-rings.svg`), the screenshots in `docs/images/` and all other graphics are original to this project and covered by the MIT License. The screenshots show the Aegis Guard interface running with synthetic data.

## Dependencies installed from registries (not redistributed here)

These are listed in `requirements.txt` and `frontend/package-lock.json` and are downloaded by `pip` and `npm`. Each keeps its own license, which `pip` and `npm` install alongside it. Nothing below is copied into this repository.

| Group | Licenses found (from package metadata, 2026-12-03) |
|---|---|
| Python, 10 direct and 85 installed packages | MIT, BSD-3-Clause, Apache-2.0 (including `biscuit-python` and `cedarpy`, whose upstream repositories are Apache-2.0 and whose packages ship an Apache LICENSE file), MPL-2.0 (`hypothesis`, test-only), ISC, PSF, Unlicense |
| JavaScript, about 400 packages in the lockfile | Mostly MIT; also ISC, Apache-2.0, MPL-2.0, BSD-2/3-Clause, BlueOak-1.0.0, 0BSD, CC-BY-4.0, Python-2.0, `(MIT OR CC0-1.0)`, and `MIT AND ISC AND BSD-3-Clause` |
| Fonts: Inter and JetBrains Mono via `@fontsource` | SIL Open Font License 1.1 |

**If you redistribute** a built copy of the frontend (the `frontend/dist` folder or a container image), the font files and bundled JavaScript dependencies travel with it, and the OFL, MIT, ISC and Apache-2.0 notices of those packages must travel too. This repository does not ship a build. The Docker image was never built; if you build one, the Python packages' licenses are included in their installed `dist-info` folders.

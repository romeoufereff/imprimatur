# ECharts 5.6.0 (test fixture)

`echarts.min.js` is Apache ECharts 5.6.0's `dist/echarts.min.js`, byte for byte (Apache-2.0;
`LICENSE` and `NOTICE` beside it). It is here so the chart-motion tests
(`scripts/test_echarts_motion.py`) run with no network and no npm cache: the engine never
loads it in a deck — a deck loads the ECharts its slides name (an offline deck vendors that
file into its own `vendor/`).

sha256 `bf4a223524e40b77c304bec67e1222cf551f14880cf42c69dc046558e11c07b1`

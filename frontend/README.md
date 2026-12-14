# SCCR Tumor Explorer frontend

See the [project README](../README.md#run-the-nextjs-frontend-on-windows) for PowerShell setup and build commands. Copy `.env.example` to `.env.local` to configure the local FastAPI and Streamlit addresses. The dashboard, record browser and comparison use the Swiss registry queried by FastAPI. The navigation also opens the existing research tools in embedded Streamlit workspaces.

This frontend adapts the [Tremor Dashboard OSS template](https://github.com/tremorlabs/template-dashboard-oss/tree/a20f619680e4582122c331bacf2efdef6daf460f). It retains the template's pnpm lockfile, Tailwind setup, Tremor Button, Badge, LineChart and shared styling utilities. The LineChart tooltip helper is local to the chart and its registry series uses the SCCR teal accent. SCCR replaces the dashboard routes, navigation, metadata and sample data. The upstream [Apache 2.0 license](LICENSE.md) is included verbatim.

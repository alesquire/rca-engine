# Real User Monitoring (RUM) Domain Analysis

<!-- TOC -->
* [Real User Monitoring (RUM) Domain Analysis](#real-user-monitoring-rum-domain-analysis)
  * [1. Business Perspective](#1-business-perspective)
  * [2. Domain Overview](#2-domain-overview)
    * [The blind spot of server-side monitoring](#the-blind-spot-of-server-side-monitoring)
    * [What RUM measures](#what-rum-measures)
    * [How RUM connects to APM](#how-rum-connects-to-apm)
    * [Why RUM matters for Root Cause Analysis](#why-rum-matters-for-root-cause-analysis)
    * [RUM vs. Synthetic Monitoring](#rum-vs-synthetic-monitoring)
    * [Web vs. Mobile: Key Differences](#web-vs-mobile-key-differences)
  * [3. Reference Systems](#3-reference-systems)
    * [Essential Ideas per Tool](#essential-ideas-per-tool)
    * [Unified Evaluation Table](#unified-evaluation-table)
  * [4. Scenarios](#4-scenarios)
    * [Business Goals to Scenarios Mapping](#business-goals-to-scenarios-mapping)
    * [1. View & Performance Monitoring](#1-view--performance-monitoring)
    * [2. Session Management & Replay](#2-session-management--replay)
    * [3. User Interaction Tracking](#3-user-interaction-tracking)
    * [4. Error & Crash Tracking](#4-error--crash-tracking)
    * [5. Frontend-to-Backend Tracing](#5-frontend-to-backend-tracing)
    * [6. Version & Release Management](#6-version--release-management)
    * [7. Module Tracking](#7-module-tracking)
    * [8. Privacy & Security](#8-privacy--security)
    * [9. Feature Flag & Experiment Correlation](#9-feature-flag--experiment-correlation)
  * [5. Telemetry Types Used in RUM Domain](#5-telemetry-types-used-in-rum-domain)
    * [DataDog Telemetry Data Model](#datadog-telemetry-data-model)
      * [DataDog RUM Event Hierarchy (from browser-sdk source)](#datadog-rum-event-hierarchy-from-browser-sdk-source)
      * [Entity Descriptions](#entity-descriptions)
    * [Telemetry Types and Transport](#telemetry-types-and-transport)
      * [Cross-Domain Telemetry Correlation](#cross-domain-telemetry-correlation)
    * [Telemetry content example](#telemetry-content-example)
    * [Session Replay Technology](#session-replay-technology)
    * [RUM Metrics Reference](#rum-metrics-reference)
      * [Web Vitals (Google-defined, measured by all engines)](#web-vitals-google-defined-measured-by-all-engines)
      * [Navigation & Load Timing Metrics](#navigation--load-timing-metrics)
      * [Mobile Vitals (no industry standard — vendor-defined)](#mobile-vitals-no-industry-standard--vendor-defined)
      * [Vendor-Specific Metrics](#vendor-specific-metrics)
  * [6. Data Model](#6-data-model)
    * [1. Design Decisions](#1-design-decisions)
    * [2. Data Model](#2-data-model)
    * [3. Entity Descriptions](#3-entity-descriptions)
      * [Catalog Entities](#catalog-entities)
      * [Telemetry-Only Entities (attributes on events, not in catalog)](#telemetry-only-entities-attributes-on-events-not-in-catalog)
    * [4. RUM-to-APM Correlation](#4-rum-to-apm-correlation)
  * [7. RUM Architecture Overview](#7-rum-architecture-overview)
    * [Module Descriptions](#module-descriptions)
  * [8. Business Requirements Coverage Summary](#8-business-requirements-coverage-summary)
<!-- TOC -->

## 1. Business Perspective

RUM monitors application behavior from the user's device — the browser or mobile app. What a business gains from implementing it:

1. **Protect revenue from silent failures.** A broken checkout button, a payment script blocked by an ad blocker, a form hidden by a CSS regression — these failures lose transactions every second they persist. Backend monitoring sees nothing because no request reaches the server. RUM detects them in real time, reducing the window between breakage and fix from hours/days (support tickets) to minutes.
2. **Reduce customer churn caused by poor experience.** Slow pages, unresponsive UI, confusing navigation drive users away without generating error signals. RUM measures this through frustration indicators (rage clicks, form abandonment, thrashed cursor) and performance metrics (load speed, interactivity, visual stability) — segmented by device, browser, geography, and app version. The business sees which user segments are suffering before they churn.
3. **Increase conversion through funnel analysis and experimentation.** RUM integrated with product analytics tracks user progression through revenue-critical funnels (sign-up → onboarding → purchase → repeat). Session replay shows where and why users drop off. A/B experiment impact is measured against the same funnel — "did variant B increase checkout completion?" — with replays per variant to understand the behavioral cause, not just the metric delta.
4. **Reduce cost of bad deployments.** A release that breaks 5% of users on a specific browser/OS combination looks normal in backend metrics. RUM catches it through version-scoped error rates and crash-free session rates — enabling fast rollback before the damage accumulates across the user base.
5. **Prioritize by business impact.** RUM quantifies problem severity in business terms: number of affected users, affected sessions, and which flows are impacted (checkout vs. settings page). An error affecting 40% of checkout sessions is a revenue emergency; the same error rate on a help page is not. Without RUM, prioritization is based on engineering intuition or loudest complaint. With RUM, it is based on measured impact on revenue-critical scenarios.
6. **Reduce recovery time.** Session replay, synchronized console logs, network waterfalls, and frontend-to-backend trace correlation let engineers reproduce and diagnose issues without guessing. Instead of "user reports checkout is broken" → hours of reproduction attempts, RUM provides the exact session, the exact error, the exact state — cutting mean time to resolution and thus the total business impact of each incident.

**For our RCA system**, RUM provides the **symptom entry point** — the user-visible degradation that starts causal chain analysis through the service topology to the root cause.

## 2. Domain Overview

### The blind spot of server-side monitoring

Server-side APM instruments services, databases, and infrastructure. It measures request latency, error rates, and resource utilization from within the system boundary. But it cannot see what happens before a request arrives or after a response leaves. A backend service may report 50ms response time on an API call, while the user stares at a white screen for 4 seconds — the gap is filled by DNS resolution, TLS negotiation, client-side rendering, third-party script execution, and image loading. None of these stages produce any backend telemetry. Conversely, a JavaScript exception that crashes a checkout form prevents the HTTP request from being sent at all — the backend registers nothing, yet the user has failed to complete a purchase.

Real User Monitoring exists to close this gap. RUM SDKs run on the user's device — in the browser or inside a mobile application — and capture what the user actually experiences: how long pages take to render, which interactions succeed or fail, which errors occur, and how the application behaves across different devices, browsers, network conditions, and geographies.

### What RUM measures

RUM collects telemetry at the client side by hooking into browser and OS-level APIs (Navigation Timing, Resource Timing, PerformanceObserver, error handlers, touch/click event listeners). The collected data falls into four categories:

- **Performance.** Page load timing, navigation between views, Web Vitals (LCP, INP, CLS — standardized metrics that quantify loading speed, interactivity, and visual stability), resource fetch durations, and long tasks that block the main thread.
- **Behavior.** User sessions (bounded sequences of activity), page/screen views within sessions, discrete user actions (clicks, taps, scrolls, form inputs), and navigation patterns.
- **Errors.** JavaScript exceptions, unhandled promise rejections, HTTP request failures (4xx/5xx), native mobile crashes, and Application Not Responding (ANR) events.
- **Context.** Device type, browser and OS version, screen resolution, geographic location, application version, and user identity (when provided).

### How RUM connects to APM

The connection between client-side and server-side telemetry is trace context propagation. When a RUM SDK sends an HTTP request (XHR, fetch), it injects a trace context header — W3C `traceparent` or a vendor-specific equivalent — into the request. The backend APM agent reads this header, creates child spans under the same trace ID, and the result is a single distributed trace that starts from a button click in the browser, passes through an API gateway, traverses microservices, hits a database, and returns. This shared trace ID is the primary correlation mechanism between RUM and APM.

### Why RUM matters for Root Cause Analysis

In most production incidents, the first observable signal is a user-facing symptom: page loads slow down, error rates spike, a mobile app starts crashing after an update. Without RUM, these symptoms surface through user complaints or support tickets — delayed, imprecise, and lacking diagnostic context.

RUM provides three things that an RCA system needs:

1. **Symptom entry point.** RUM identifies the affected page, action, and user segment. It answers "what is broken and for whom" — a prerequisite for starting the causal chain analysis. Some engines go further with **automatic dimensional analysis**: when an anomaly is detected, the system scans all tag dimensions (browser, OS, region, app version, device type) and identifies which values are statistically over-represented in the anomaly — e.g., "87% of errors come from Chrome 120 on Android 14." This narrows the scope before full causal chain traversal. Splunk calls this [Tag Spotlight](https://docs.splunk.com/observability/en/rum/rum-tag-spotlight.html), DataDog does it via [Watchdog RUM](https://docs.datadoghq.com/watchdog/), Dynatrace via Davis AI multidimensional analysis.
2. **Bridge to root cause.** Trace IDs embedded in RUM telemetry connect the frontend symptom to the backend component where the fault originates. An RCA algorithm can follow the trace from the slow page load to the overloaded database query.
3. **Impact quantification.** Session counts, affected user counts, and crash-free rate changes allow the RCA system to prioritize: a root cause that degrades 40% of checkout sessions is more urgent than one affecting 0.1% of settings page loads.

### RUM vs. Synthetic Monitoring

RUM should not be confused with Synthetic Monitoring. Synthetic monitoring executes scripted transactions from controlled locations at regular intervals — it answers "is the system working right now from these locations?" RUM captures data from real production users — it answers "what are actual users experiencing?" Synthetic monitoring detects outages proactively (before users notice); RUM detects experience degradations that depend on real-world conditions (device diversity, network variance, user behavior patterns). Both are complementary; this document focuses exclusively on RUM.

### Web vs. Mobile: Key Differences

While web and mobile RUM share the same business goals and high-level telemetry types (events, traces, logs, replays), the underlying mechanisms, metrics, failure modes, and operational constraints differ significantly. The table below summarizes these differences across all aspects relevant to RCA system design.

| Aspect | Web (Browser) | Mobile (iOS / Android) |
|--------|--------------|----------------------|
| **Instrumentation API** | Browser-standard APIs: Navigation Timing, Resource Timing, PerformanceObserver, MutationObserver, `window.onerror`. Uniform across all browsers. | OS-specific APIs: Activity/Fragment lifecycle (Android), UIViewController/SwiftUI lifecycle (iOS). Each platform requires a separate SDK implementation. |
| **View tracking** | Automatic via URL and History API. SPA route changes detected by intercepting `pushState`/`replaceState`. View name = parameterized route (`/users/:id`). | Automatic via Activity/Fragment/ViewController lifecycle callbacks. No URL concept — view name = class name or screen identifier. Cross-platform frameworks (React Native, Flutter) add a third navigation model. |
| **Performance metrics** | Web Vitals (LCP, INP, CLS, FCP, TTFB) — standardized by Google, measured via PerformanceObserver. DOM-centric: long tasks, DOM interactive, resource waterfall. | Mobile Vitals — no industry standard. App startup time (cold start: process creation → first frame; warm start: activity re-creation; hot start: brought to foreground). Slow frames (>16ms render), frozen frames (>700ms). No equivalent of LCP/CLS — rendering model is fundamentally different. |
| **Error types** | JS exceptions (`TypeError`, `ReferenceError`), unhandled promise rejections, HTTP errors (4xx/5xx). All errors are managed-language exceptions with JS stack traces. | Native crashes (SIGSEGV, SIGABRT, SIGBUS — process terminates, stack trace captured post-mortem), managed exceptions (Java/Kotlin/Swift), ANR (main thread blocked >5s on Android, watchdog termination on iOS), OOM kills (OS terminates process due to memory pressure — no crash report generated, only session gap). Each error type requires different capture and symbolication mechanisms. |
| **Crash reporting** | No true "crash" concept — JS exceptions don't terminate the browser tab (unless unrecoverable). Errors are captured in-process. `beforeunload` handles page abandonment. | Native crashes terminate the process. Crash data is written to disk by a signal handler and sent on next app launch. Requires symbol/dSYM upload for stack trace de-obfuscation. Crash-free rate is the primary release health metric. |
| **Session model** | Tab-based. Inactivity timeout (15-30 min) + max duration (4 hr). Page Visibility API detects background tabs. Session ends when tab is closed — `beforeunload` event. User can have multiple tabs = multiple concurrent sessions. | App lifecycle-based. Foreground/background transitions (not just inactivity) define session boundaries. Process may be killed by OS at any time without notification. Session may have gaps (app backgrounded for hours, then resumed). Multiple app instances are rare but possible (split-screen, multi-window on Android). |
| **Session Replay** | DOM mutation recording via MutationObserver or rrweb. Captures structural changes to the DOM tree. Mature technology — rrweb is de-facto standard. ~10-50 KB/s. | Screenshot-based (periodic screenshots composited into video) or view hierarchy serialization (capturing native view tree structure). No DOM — mobile replay is fundamentally a different technology. Less mature: DataDog Mobile Session Replay is GA, Sentry mobile replay is experimental. Significantly higher data volume than web replay. |
| **Network monitoring** | XHR/fetch interception via monkey-patching global objects. All HTTP traffic goes through these APIs. WebSocket monitoring is limited. | URLSession (iOS) / OkHttp (Android) interceptors. Must handle gRPC, WebSocket, custom protocols. Network type monitoring (WiFi, cellular, offline) is critical — connectivity changes affect behavior. |
| **Offline & connectivity** | Browser is almost always online. Offline-first web apps are rare. No SDK-level offline buffering in most engines. | Intermittent connectivity is normal. SDKs must buffer events locally (SQLite, file system) and send when connectivity is restored. Batch size and retry logic are critical for data completeness. Network type (WiFi vs. cellular) affects both user experience and telemetry volume. |
| **Version distribution** | All users get the latest version immediately on deployment. No version coexistence (except cached service workers). Rollback is server-side. | App store distribution — multiple versions coexist for months or years. Users may ignore updates. Forced update mechanisms are optional. Version fragmentation creates long-tail support burden. Version-scoped RCA must handle 10-100 active versions simultaneously. |
| **Trace context propagation** | HTTP header injection on XHR/fetch calls. Configured via `allowedTracingUrls` or equivalent. Same-origin policy and CORS affect header propagation. | HTTP interceptor on URLSession/OkHttp. No CORS restrictions. But must also handle gRPC metadata injection, and non-HTTP communication patterns (push notifications, deep links triggering backend calls). |
| **Privacy & consent** | Cookie consent banners, GDPR conditional SDK initialization. Privacy controlled at DOM element level (CSS selectors for masking). Third-party scripts may interfere with consent. | App Tracking Transparency (iOS ATT prompt required since iOS 14.5), Google Play data safety declarations. Privacy controlled at view/field level. App review process may reject apps with excessive data collection. |
| **Resource monitoring** | Full resource waterfall: every script, stylesheet, image, font load captured via Resource Timing API with detailed timing breakdown. Third-party resource detection. | No equivalent of Resource Timing API. HTTP request/response monitoring only (not static resources). Image/asset loading is framework-internal and not observable via standard APIs. |

**Implications for our RCA system:**

1. **Separate metric models.** Web Vitals and Mobile Vitals are not comparable — the View entity must support different metric sets per platform. Aggregation dashboards cannot mix LCP with cold start time.
2. **Different error severity models.** A JS exception is recoverable (user retries); a native crash terminates the session. Crash-free rate is meaningful for mobile but less so for web. The RCA system must weight mobile crashes higher than web errors of similar count.
3. **Version coexistence.** Mobile version analysis must handle long-tail distribution across 10-100 active versions. A "new error" on mobile may appear in a version released weeks ago but only now reaching significant adoption. Web version analysis is simpler — one active version at a time.
4. **Offline gaps.** Mobile sessions may have telemetry gaps (app backgrounded, no connectivity). The RCA system must handle delayed telemetry arrival and out-of-order events — a crash report may arrive hours after the session it belongs to.
5. **Replay technology.** Web replay (DOM mutations) and mobile replay (screenshots or view hierarchy) produce structurally different data. The Replay Assembler (§7) must support both formats, or separate pipelines are needed.

## 3. Reference Systems

Twelve RUM tools were evaluated — seven established platforms with full APM integration, and five newer tools that introduce disruptive approaches (replay-first debugging, tagless autocapture, ML frustration detection, product-observability convergence). The table below provides a unified comparison. Per-tool essential ideas follow.

### Essential Ideas per Tool

| Tool | Core Differentiator |
|------|-------------------|
| **Dynatrace** | Auto-inject agent, no-sampling capture. Smartscape topology makes every RUM entity a graph node — enables automatic frontend-to-backend RCA via Davis AI. [Docs](https://docs.dynatrace.com/docs/platform-modules/digital-experience) |
| **DataDog** | Richest event hierarchy (session→view→action→resource/error/long task). Frustration signals (rage/dead clicks) auto-detected. Deep APM trace correlation per RUM event. [Docs](https://docs.datadoghq.com/real_user_monitoring/) |
| **Sentry** | Error tracking origin — best-in-class stack trace grouping, breadcrumbs, release health (crash-free rate). Open-source self-hosted (BSL). No infrastructure/topology layer. [Docs](https://docs.sentry.io/) |
| **Grafana Faro** | Fully open-source (MIT). OTel-native, W3C Trace Context. Integrates with Grafana stack (Loki, Tempo, Mimir). Web-only, no mobile SDK. [Docs](https://grafana.com/docs/grafana-cloud/monitor-applications/frontend-observability/) |
| **Elastic RUM** | Same transaction/span model as backend APM — frontend appears in service map alongside backend. Web-only, no session replay. [Docs](https://www.elastic.co/guide/en/apm/agent/rum-js/current/intro.html) |
| **New Relic** | Most mature platform — full session replay, Core Web Vitals, separate mobile SDKs (iOS/Android/RN/Flutter). Proprietary, consumption-priced. [Docs](https://docs.newrelic.com/docs/browser/browser-monitoring/getting-started/introduction-browser-monitoring/) |
| **Splunk RUM** | Built directly on OTel SDK (`@opentelemetry/sdk-trace-web`). Standard OTLP format. Tag Spotlight for automatic dimensionality analysis. [Docs](https://docs.splunk.com/observability/en/rum/intro-to-rum.html) |
| **LogRocket** | Replay-first workflow: start from session recording, not aggregate metrics. Galileo AI auto-prioritizes sessions by ML-detected impact. State management capture (Redux/Vuex). No backend APM. [Docs](https://logrocket.com/features) |
| **FullStory** | Tagless autocapture — every interaction recorded without instrumentation code. Frustration scoring (0-100) via ML: rage clicks, dead clicks, thrashed cursor. Enables retroactive analysis. [Docs](https://www.fullstory.com/platform/autocapture/) |
| **Highlight.io** | Open-source (Apache 2.0) full-stack: session replay + errors + logs + OTel traces in one platform. Self-hosted via Docker/Helm. ClickHouse-based. [Docs](https://highlight.io/docs/getting-started/overview) |
| **PostHog** | Product analytics + RUM convergence: funnels, session replay, feature flags, A/B tests in single data model (MIT core). RCA can scope to flag variant. Shallow RUM depth (no Web Vitals trending, no distributed tracing). [Docs](https://posthog.com/docs/session-replay) |
| **OpenReplay** | Self-hosted-first (ELv2). Live co-browsing ("Assist") for real-time user support. WebSocket streaming, custom DOM recorder (~25KB SDK). [Docs](https://github.com/openreplay/openreplay) |

### Unified Evaluation Table

| Tool | License | Web | Mobile | Session Replay | Backend APM Correlation | Frustration Detection | Autocapture | Version Tracking | Self-Hosted | Telemetry Protocol |
|------|---------|-----|--------|---------------|------------------------|----------------------|-------------|-----------------|------------|-------------------|
| Dynatrace | Commercial | Yes | Yes | Yes | Yes (PurePaths) | No | No | Yes | No | Proprietary |
| DataDog | Commercial | Yes | Yes | Yes | Yes (trace ID) | Yes | No | Yes | No | Proprietary |
| Sentry | BSL / SaaS | Yes | Yes | Yes | Yes (W3C/sentry-trace) | No | No | Yes (release health) | Yes | Proprietary (envelope) |
| Grafana Faro | MIT | Yes | No | Partial | Yes (W3C) | No | No | Yes | Yes | OTLP |
| Elastic RUM | Elastic 2.0 | Yes | No | No | Yes (W3C) | No | No | Yes | Yes | Elastic intake / W3C |
| New Relic | Commercial | Yes | Yes | Yes | Yes (trace ID) | No | No | Yes | No | Proprietary |
| Splunk RUM | Commercial | Yes | Yes | Yes | Yes (W3C) | No | No | Yes | No | OTLP |
| LogRocket | Commercial | Yes | Yes | Yes (primary) | Partial (session ID) | Yes (Galileo AI) | No | Yes | No | Proprietary |
| FullStory | Commercial | Yes | Yes | Yes (primary) | No | Yes (scoring 0-100) | Yes | No | No | Proprietary |
| Highlight.io | Apache 2.0 | Yes | Partial | Yes (primary) | Yes (OTel traces) | No | No | Yes | Yes | OTLP |
| PostHog | MIT (core) | Yes | Partial | Yes | No | No | Yes | Yes (feature flags) | Yes | Proprietary |
| OpenReplay | ELv2 | Yes | No | Yes (primary) | No | No | No | Yes | Yes (primary) | Proprietary |


## 4. Scenarios

The following scenarios are derived from capabilities observed across all 12 reference RUM engines (§3).

### Business Goals to Scenarios Mapping

| Business Goal (§1) | Scenarios |
|-------------------|-----------|
| **1. Protect revenue from silent failures** | §4.1 View & Performance, §4.3 User Interaction, §4.4 Error & Crash, §4.5 Frontend-to-Backend Tracing |
| **2. Reduce customer churn** | §4.1 View & Performance, §4.3 User Interaction |
| **3. Increase conversion** | §4.9 Feature Flag & Experiment Correlation |
| **4. Reduce cost of bad deployments** | §4.4 Error & Crash, §4.6 Version & Release, §4.7 Module Tracking, §4.9 Feature Flag Correlation |
| **5. Prioritize by business impact** | §4.2 Session Management, §4.7 Module Tracking |
| **6. Reduce recovery time** | §4.2 Session Management & Replay, §4.5 Frontend-to-Backend Tracing |

### 1. View & Performance Monitoring

All engines treat page/screen load as the primary monitored event. The SDK hooks into browser APIs (Navigation Timing, Resource Timing, PerformanceObserver) to capture timing milestones (DNS, TCP, TLS, TTFB, DOM parsing, onLoad), Web Vitals (LCP, INP, CLS), and resource fetches (XHR, fetch, scripts, images, fonts). For SPAs, route changes are detected via History API interception and create separate measurement windows. Resource events capture URL, status code, duration, transfer size, and timing breakdown. DataDog additionally tracks Long Tasks (main thread blocked >50ms). Dynatrace adds "Visually Complete" and "Speed Index" computed from visual rendering progress. Mobile SDKs capture equivalent metrics: app startup time (cold/warm start), screen render duration, and frame rendering rates.

Example: Dynatrace measures a page load with `domInteractive: 320ms`, `visuallyComplete: 890ms`, `speedIndex: 650ms` and flags it as "Tolerating" against its Apdex threshold. Source: [Dynatrace RUM Metrics](https://docs.dynatrace.com/docs/platform-modules/digital-experience/web-applications/analysis/waterfall-analysis)

### 2. Session Management & Replay

Most engines define a session as a continuous period of user activity identified by a generated session ID, bounded by inactivity timeout and maximum duration (DataDog, New Relic, Splunk: 15 min / 4 hr; Dynatrace: 30 min / 4 hr). Sessions aggregate child events (views, actions, errors) and can be enriched with user identity and custom properties. Seven engines (Dynatrace, DataDog, Sentry, New Relic, Splunk, LogRocket, FullStory, Highlight.io, OpenReplay) provide Session Replay — DOM-level recordings via MutationObserver or rrweb that capture snapshots and incremental mutations for visual reproduction. OpenReplay extends replay to real-time: its "Assist" feature enables live co-browsing where engineers see the user's session as it happens and can take control for real-time diagnosis. Session counts and crash-free rates serve as impact quantification dimensions for RCA prioritization.

Example: In DataDog, a session captures 12 views, 34 actions, 2 errors over 8 minutes. Session Replay shows the user encountered a broken checkout form. Source: [DataDog Sessions](https://docs.datadoghq.com/real_user_monitoring/browser/data_collected/#session)

### 3. User Interaction Tracking

Engines capture discrete user interactions (clicks, taps, form submissions, scrolls) within views. Traditional engines (Dynatrace, DataDog, Elastic, Splunk) auto-instrument click events by listening to DOM event handlers, resolving action names from element attributes (`text`, `aria-label`, `data-dd-action-name`). Newer tools take two further approaches. **Frustration detection** (DataDog, FullStory, LogRocket): identifies user struggle through behavioral signals even when no error occurs — rage clicks (≥3 clicks in <1s on same element), dead clicks (no DOM/network effect), error clicks (click followed by exception), thrashed cursor, form abandonment. FullStory aggregates these into a per-session frustration score (0-100). **Tagless autocapture** (FullStory, PostHog): captures every DOM interaction without explicit instrumentation, enabling retroactive analysis of events not planned in advance. LogRocket extends this to application state (Redux/Vuex/NgRx transitions). For RCA, frustration spikes are a new anomaly signal class alongside error rate and latency.

Example: A user clicks "Submit Order" five times rapidly on a frozen button. DataDog records `frustration.type: rage_click`. No backend error exists — the button had CSS `pointer-events: none` from a broken deploy. Source: [DataDog Frustration Signals](https://docs.datadoghq.com/real_user_monitoring/frustration_signals/), [FullStory Frustration Scoring](https://help.fullstory.com/hc/en-us/articles/360020624234-What-is-Frustration-Scoring)

### 4. Error & Crash Tracking

All engines capture JavaScript exceptions (`window.onerror`, unhandled promise rejections) and HTTP request errors (4xx/5xx). Errors are grouped into Issues using stack trace fingerprinting — similar stack traces are deduplicated into a single issue with occurrence count and user impact. All engines support source map uploads for de-obfuscation. DataDog and Sentry provide Git integration linking errors to causative commits. Mobile SDKs (Dynatrace, DataDog, Sentry, New Relic) additionally capture native crashes (signal-level with symbolicated stack traces) and ANR events (main thread blocked beyond threshold). No engine natively distinguishes "user errors" from "technical errors" — this requires custom tagging.

Example: DataDog groups a minified `TypeError` with 2,400 occurrences into one Issue. Source maps resolve the trace to `checkout.ts:142`, Git metadata identifies the commit. Source: [DataDog Error Tracking](https://docs.datadoghq.com/real_user_monitoring/error_tracking/)

### 5. Frontend-to-Backend Tracing

All traditional engines inject trace context headers into outgoing HTTP requests to correlate frontend actions with backend spans. Dynatrace, DataDog, and New Relic use proprietary headers alongside W3C `traceparent`/`tracestate`. Grafana Faro, Elastic, and Splunk use W3C Trace Context natively. Sentry uses `sentry-trace` and `baggage` headers. This creates end-to-end traces from user click through microservices, databases, and back. Dynatrace has the deepest integration — user actions link directly to PurePaths with navigable business transaction definitions. No engine has a first-class "business transaction" entity at the RUM layer — multi-action flows require manual instrumentation or session-level reconstruction. Innovative tools (LogRocket, FullStory, PostHog, OpenReplay) lack distributed tracing — correlation is limited to session ID injection or absent.

Example: User clicks "Place Order". Dynatrace injects trace headers into `POST /api/orders`. The session view shows: click → 12 service calls → 3 DB queries → queue message. Source: [Dynatrace Waterfall](https://docs.dynatrace.com/docs/platform-modules/digital-experience/web-applications/analysis/waterfall-analysis)

### 6. Version & Release Management

All engines support tagging telemetry with an application version set during SDK initialization. Mature platforms go further: Sentry provides Release Health (crash-free session/user rates per release, regression detection, "Resolved in Next Release" workflow). DataDog offers Deployment Tracking with side-by-side version comparison of error rates, loading times, and user sessions. Dynatrace's Davis AI automatically scopes anomalies to a specific version. New Relic supports deployment markers for before/after comparison. PostHog correlates versions with feature flag variants. Grafana Faro, Elastic, and Splunk support version tagging but lack dedicated regression detection UIs.

Example: Sentry shows that release `2.4.0` dropped crash-free session rate from 99.5% to 97.2%, flags 3 new issues first seen in this release. Source: [Sentry Releases](https://docs.sentry.io/product/releases/)

### 7. Module Tracking

Web and mobile applications are composed of modules (independently deployable units: micro-frontends, feature libraries, native frameworks). Errors, performance metrics, and user actions can originate from a specific module, and diagnosing a problem requires knowing which module is responsible. Dynatrace supports application-level grouping with user action attribution to detected components. DataDog allows `service` tag per RUM application to separate frontend modules. Sentry tracks errors per release artifact (source map bundle), effectively providing module-level error grouping when artifacts are uploaded per module. No engine has a first-class "module" entity with independent versioning in RUM — the pattern is to either: (a) register separate RUM applications per module (each with own SDK instance and version tag), or (b) tag telemetry with a custom `module` attribute and filter/aggregate on the backend. For our system, Module should be a catalog entity with its own version lifecycle, linked to Application and participating in error/performance aggregation.

Example: A micro-frontend architecture has modules `checkout`, `catalog`, `account`. Each initializes a separate DataDog RUM application with its own `version` tag. An error spike in `checkout@2.1.0` is isolated without noise from other modules. Source: [DataDog RUM Multiple Applications](https://docs.datadoghq.com/real_user_monitoring/browser/setup/)

### 8. Privacy & Security

All engines provide mechanisms to control what user data is captured. Session Replay requires the most careful configuration: DataDog defaults to `mask` mode (all text replaced with `***`), Dynatrace offers configurable masking rules, Sentry uses rrweb privacy settings. All engines support `beforeSend` / data scrubbing callbacks to filter PII before data leaves the browser. GDPR consent integration is typically handled by conditionally initializing the SDK. On the security side, RUM engines are not security products — none provide fraud detection or WAF capabilities. Dynatrace is the only engine with runtime vulnerable library detection (CVEs in third-party JS). Sentry surfaces dependency vulnerabilities via GitHub/Dependabot integration. No engine provides automatic PII detection or client-side anomaly-based security monitoring.

Example: Dynatrace detects `lodash@4.17.15` with CVE-2020-8203 (CVSS 7.4) in "eCommerce Frontend". Source: [Dynatrace Vulnerability Analytics](https://docs.dynatrace.com/docs/platform-modules/application-security/vulnerability-analytics)

### 9. Feature Flag & Experiment Correlation

PostHog introduced first-class integration between feature flags, A/B experiments, and session replay within a single data model. When a feature flag is evaluated, the flag name and variant are recorded as properties on all subsequent events. This enables: filtering replays by flag variant, correlating experiment results with error/performance metrics, and scoping RCA to a specific variant ("errors only occur for users with flag `new-checkout-v2` enabled"). Traditional RUM tools lack this integration — feature flags live in separate systems (LaunchDarkly, Split.io), and correlation requires manual data joining. DataDog supports partial correlation via custom tags. For RCA, a root cause that only manifests for a specific flag variant is invisible to tools that don't capture flag state.

Example: PostHog shows that users with `new-payment-flow` (variant B) have 3x higher error rate than variant A. Session replays filtered by variant B reveal a race condition. Source: [PostHog Experiments](https://posthog.com/docs/experiments)


## 5. Telemetry Types Used in RUM Domain

### DataDog Telemetry Data Model

```plantuml
@startuml

class Application{
    name: string
    service: string
}

class UserSession{
    session.id : string
    version: string
    ip: string
    browser: string
    user.id: string
    device.type: string
    isActive : boolean
}

Application o-- UserSession

package UserJourney{
    class View{
        view.id : string
        url: string
    }
    
    class Event
    
    class Action extends Event
    
    class Resource extends Event
    
    class Error extends Event
    
    class LongTask extends Event
    
    class Vitals extends Event
    
    View o-- Event
}
package FrontendPerformance{
    class Summary
}


UserSession o-- View
UserSession o-r- Summary

package APM{
    class Trace
    
    class Service

}

Event -r->Trace

Application -r-> Service : loaded from

@enduml

```

#### DataDog RUM Event Hierarchy (from [browser-sdk source](https://github.com/DataDog/browser-sdk/blob/main/packages/rum-core/src/rumEvent.types.ts))

The confusion between "Action, Error, Resource, Long Task, Vitals" and "Click, Fetch, Custom, View Load" arises because these exist at **different levels**. The first set are **RUM Event Types** — top-level categories. The second set are **sub-type values within** those event types (e.g., Click is an `action.type`, Fetch is a `resource.type`, View Load is a `view.loading_type`).

```plantuml
@startuml
skinparam linetype ortho

class Application {
    id: string
    name: string
    service: string
}

class Session {
    session.id: string
    session.type: user | synthetics | ci_test
    user.id: string
    device.type: mobile | desktop | tablet
}

Application "1" o-- "*" Session

package "RUM Event Types" {

    class ViewEvent {
        view.id: string
        view.url: string
        view.loading_type: initial_load | route_change\n  | activity_display | fragment_display\n  | view_controller_display
        view.time_spent: ns
        view.performance: Web Vitals (LCP, FCP, INP, CLS) ⟵ <i>web</i>
        view.memory_average, view.freeze_rate, ... ⟵ <i>mobile</i>
    }

    class ActionEvent {
        action.id: string
        action.type: click | tap | scroll\n  | swipe | custom | application_start
        action.target.name: string
        action.frustration.type[]: rage_click\n  | dead_click | rage_tap | ...
    }

    class ResourceEvent {
        resource.id: string
        resource.type: xhr | fetch | document\n  | css | js | image | native | ...
        resource.url: string
        resource.method: HTTP method
        resource.status_code: int
        resource.duration: ns
        --
        _dd.trace_id: string
        _dd.span_id: string
    }

    class ErrorEvent {
        error.id: string
        error.message: string
        error.source: source | console | network | ...
        error.handling: handled | unhandled
        error.is_crash: boolean ⟵ <i>mobile</i>
        error.category: ANR | App Hang | ... ⟵ <i>mobile</i>
    }

    class LongTaskEvent {
        <i>web only</i>
        long_task.duration: ns
        long_task.entry_type: long-task\n  | long-animation-frame
    }

    class VitalEvent {
        vital.id: string
        vital.name: string
        vital.type: duration | operation_step
        vital.duration: ns
    }
}

Session "1" o-- "*" ViewEvent
ViewEvent "1" o-- "*" ActionEvent
ViewEvent "1" o-- "*" ResourceEvent
ViewEvent "1" o-- "*" ErrorEvent
ViewEvent "1" o-- "*" LongTaskEvent

ActionEvent "1" o-- "*" ResourceEvent : triggers
ActionEvent "1" o-- "*" ErrorEvent : triggers

Session "1" o-- "*" VitalEvent

package "Session Replay" #LightYellow {

    class ReplaySegment {
        segment_id: string
        records_count: int
        start: timestamp
        end: timestamp
        source: browser | android | ios
        has_full_snapshot: boolean
    }

    class ReplayRecord {
        type: FullSnapshot | IncrementalSnapshot\n  | Meta | Focus | ViewEnd | VisualViewport\n  | FrustrationRecord
        timestamp: ms
        data: record-type-specific payload
    }

    ReplaySegment "1" o-- "*" ReplayRecord
}

Session "1" o-- "*" ReplaySegment : has_replay = true

package "APM Domain" #LightBlue {

    class Service {
        service.name: string
    }

    class Trace {
        trace_id: string
    }

    class Span {
        span_id: string
        parent_span_id: string
        operation_name: string
        duration: ns
    }

    Service "1" o-- "*" Trace
    Trace "1" o-- "*" Span
    Span "0..1" o-- "*" Span : parent
}

Application -r-> Service : service = service.name
ResourceEvent -r-> Span : _dd.trace_id / _dd.span_id\n(xhr, fetch, beacon only)

note bottom of ViewEvent
  **Anchor event.** All child events
  inherit view.id. Web Vitals live under
  view.performance.* (lcp, fcp, inp, cls).
  Mobile Vitals live directly on view.*
  (memory, cpu_ticks, freeze_rate).
end note

@enduml
```

#### Entity Descriptions

| Entity | Domain | Platform | DataDog Storage Model | Description | Key Relationships |
|--------|--------|----------|----------------------|-------------|-------------------|
| **Application** | RUM | Both | **Configuration entity** — created via UI/API before telemetry collection; has `applicationId`, `clientToken`. Not a telemetry event. | Monitored frontend application. Identified by `id` and `name`. | Contains Sessions; maps to APM Service via `service` field |
| **Session** | RUM | Both | **Telemetry attribute** — `session.*` fields (`id`, `type`, `is_active`, `has_replay`) embedded on every RUM event. No dedicated `session` event type exists in SDK (`RumEventType` enum has only 6 types). Session Explorer is a server-side aggregation view. Source: [browser-sdk RumEventType](https://github.com/DataDog/browser-sdk/blob/main/packages/rum-core/src/rawRumEvent.types.ts), [assembly.ts](https://github.com/DataDog/browser-sdk/blob/main/packages/rum-core/src/domain/assembly.ts) | User's continuous interaction period. Expires after 15 min inactivity or 4 h max. Typed as `user`, `synthetics`, or `ci_test`. | Contains Views and Vitals |
| **ViewEvent** | RUM | Both | **Dedicated event** (`type: "view"`) — individually stored JSON document in RUM intake | Anchor event — all child events carry its `view.id`. **Web:** page load/SPA navigation (`initial_load`, `route_change`); collects Web Vitals (LCP, FCP, INP, CLS) and DOM timing. **Mobile:** screen display (`activity_display`, `fragment_display`, `view_controller_display`); collects Mobile Vitals (memory, CPU ticks, slow/frozen frame rates). | Contains Actions, Resources, Errors, LongTasks |
| **ActionEvent** | RUM | Both | **Dedicated event** (`type: "action"`) — individually stored JSON document in RUM intake | User interaction. **Web:** `click`, `scroll`, `custom`; frustration: `rage_click`, `dead_click`, `error_click`. **Mobile:** `tap`, `swipe`, `scroll`, `custom`, `application_start`, `back`; frustration: `rage_tap`, `error_tap`. | Triggers Resources and Errors; belongs to View |
| **ResourceEvent** | RUM | Both | **Dedicated event** (`type: "resource"`) — individually stored JSON document in RUM intake | Network request or asset load. **Primary RUM↔APM bridge**: carries `_dd.trace_id` + `_dd.span_id` for `xhr`/`fetch`/`beacon` types. **Web:** adds `render_blocking_status`, `delivery_type`, GraphQL support. **Mobile:** adds `native` resource type. | Correlates to APM Span; belongs to View and optionally to Action |
| **ErrorEvent** | RUM | Both | **Dedicated event** (`type: "error"`) — individually stored JSON document in RUM intake | Error occurrence. Classified as `handled` or `unhandled`. **Web:** sources = `source`, `console`, `network`, `custom`, `report`; CSP violation tracking. **Mobile:** adds `error.category` (`ANR`, `App Hang`, `Watchdog Termination`, `Memory Warning`), `error.is_crash` flag for crash detection. | Belongs to View and optionally to Action; network errors carry HTTP context but no direct trace_id |
| **LongTaskEvent** | RUM | **Web only** | **Dedicated event** (`type: "long_task"`) — individually stored JSON document in RUM intake | UI thread blocking task (>50 ms). Entry type: `long-task` or `long-animation-frame` (LoAF with script attribution). Mobile equivalent is ANR/App Hang in ErrorEvent. | Belongs to View |
| **VitalEvent** | RUM | Both | **Dedicated event** (`type: "vital"`) — individually stored JSON document in RUM intake | Custom performance measurement. `duration` (single timing) or `operation_step` (multi-step with start/update/retry/end). | Belongs to Session (not scoped to View) |
| **ReplaySegment** | RUM | Both | **Dedicated object** — uploaded independently to dedicated replay intake as compressed JSON (`{"records":[...], ...metadata}`). Not part of the RUM event stream. Source: [browser-sdk segment.ts](https://github.com/DataDog/browser-sdk/blob/main/packages/rum/src/domain/segmentCollection/segment.ts) | A chunk of session replay data. Contains a sequence of ReplayRecords. **Web:** DOM mutation recordings based on [rrweb](https://github.com/rrweb-io/rrweb) format (~10–50 KB/s compressed). **Mobile:** periodic screenshot captures (~1–2 fps, ~100–500 KB/s). Each segment carries `source` (browser/android/ios), `has_full_snapshot` flag, and time boundaries. Source: [DataDog Session Replay](https://docs.datadoghq.com/real_user_monitoring/session_replay/) | Belongs to Session (linked via `session.id`); correlated with ViewEvents via timestamp overlap |
| **ReplayRecord** | RUM | Both | **Embedded in parent** — array element within ReplaySegment's `records` array. Not independently stored or addressable. Record types enumerated in [sessionReplayConstants.ts](https://github.com/DataDog/browser-sdk/blob/main/packages/rum/src/types/sessionReplayConstants.ts): FullSnapshot(2), IncrementalSnapshot(3), Meta(4), Focus(6), ViewEnd(7), VisualViewport(8), FrustrationRecord(9), Change(12) | Individual record within a ReplaySegment. **Web types:** `FullSnapshot` (serialized DOM tree), `IncrementalSnapshot` (mutations, mouse moves, scroll, input, media interaction), `Meta` (viewport, URL), `Focus`, `ViewEnd`, `VisualViewport`, `FrustrationRecord`. **Mobile:** screenshot frame with touch event overlay. Each record carries a millisecond timestamp for playback synchronization. | Belongs to ReplaySegment; FullSnapshot enables replay start from any segment |
| **Service** | APM | — | **Auto-discovered entity** — created automatically from `service` tag on ingested spans. Ages out after 30 days with no traces. Enriched via Software Catalog. Source: [Service Map docs](https://docs.datadoghq.com/tracing/services/services_map/) | Backend service producing traces. Linked to RUM Application by shared `service.name`. | Produces Traces |
| **Trace** | APM | — | **Logical aggregate** — not stored as a unit. Reconstructed from spans sharing the same `trace_id`. "Each trace consists of one or more spans." Source: [DataDog Tracing Glossary](https://docs.datadoghq.com/tracing/glossary/) | Distributed trace — end-to-end request flow. Identified by `trace_id` (64 or 128-bit). | Contains Spans; linked from ResourceEvent via `_dd.trace_id` |
| **Span** | APM | — | **Dedicated stored object** — individually ingested, indexed, and retained. Primary unit of APM storage. "To each span ingested, there is attached a unique ingestion reason." Retention filters operate at span level. Source: [Ingestion Mechanisms](https://docs.datadoghq.com/tracing/trace_pipeline/ingestion_mechanisms/), [Trace Retention](https://docs.datadoghq.com/tracing/trace_pipeline/trace_retention/) | Parent-child hierarchy; root span linked from ResourceEvent via `_dd.span_id` |

### Telemetry Types and Transport

DataDog RUM uses **three separate SDK packages** on the browser side, each producing its own telemetry type and shipping to its own intake endpoint. On mobile, a single SDK handles all three. There are no frontend-generated traces as a standalone signal — trace context is injected into HTTP requests (ResourceEvent) and stitched with backend traces on the server side.

| Telemetry Type | SDK Package (Browser) | What It Contains | Transport |
|---|---|---|---|
| **RUM Events** | `@datadog/browser-rum` | View, Action, Resource, Error, LongTask, Vital events. Newline-delimited JSON. Each event is a self-contained JSON object from the schema above. | HTTPS POST to `/api/v2/rum` intake. Uses `fetch` API (primary) or `navigator.sendBeacon` (on page exit). No content-type header (avoids CORS preflight). Optional `deflate` compression. Payload limit ~16 KiB. |
| **Logs** | `@datadog/browser-logs` (separate SDK, optional) | `console.log/warn/error/info/debug` forwarding (configurable via `forwardConsoleLogs`), custom logger entries, breadcrumbs. Each log is a JSON object with `message`, `status`, `origin`, `session_id`, `view.id`. | HTTPS POST to `/api/v2/logs` intake. Same transport mechanism as RUM. Correlated with RUM via shared `session.id` + `view.id` when both SDKs are initialized together. |
| **Session Replay** | Bundled in `@datadog/browser-rum` (not in `rum-slim`) | DOM snapshots + incremental mutations (web). Screenshots (mobile). Separate binary/structured stream, not JSON events. | HTTPS POST to dedicated replay intake endpoint. Sent as compressed segments. Higher data volume (~10–50 KB/s). |

**Mobile SDK** (`dd-sdk-android`, `dd-sdk-ios`): single SDK produces all three types. Events are batched locally in [TLV (tag-length-value) encoding](https://github.com/DataDog/dd-sdk-android), stored on disk, and uploaded via HTTPS POST in background. Batch size and upload frequency are configurable.

**Key points about Logs and Traces:**
- **Logs** are NOT part of the RUM event schema. They are a separate telemetry signal produced by a separate SDK (`@datadog/browser-logs`). The correlation with RUM happens via shared `session.id` and `view.id` attributes, not by embedding logs inside RUM events. Source: [Browser Log Collection](https://docs.datadoghq.com/logs/log_collection/javascript/), [Connect RUM and Logs](https://docs.datadoghq.com/real_user_monitoring/correlate_with_other_telemetry/logs/)
- **Traces** are NOT generated on the frontend as a separate signal. The RUM SDK injects trace context headers (`W3C traceparent` + `x-datadog-*`) into outgoing XHR/fetch/beacon requests. The backend APM agent picks up these headers and produces spans. The correlation fields (`_dd.trace_id`, `_dd.span_id`) on ResourceEvent are populated by the SDK to enable linking, but the actual trace is assembled server-side. Source: [Connect RUM and Traces](https://docs.datadoghq.com/tracing/other_telemetry/rum/)

#### Cross-Domain Telemetry Correlation

```plantuml
@startuml
!include https://raw.githubusercontent.com/plantuml-stdlib/C4-PlantUML/master/C4_Container.puml

title Cross-Domain Telemetry Correlation Flow

Person(user, "User", "User of Browser/Mobile App")

package "Browser / Mobile App" {
  [RUM SDK "@datadog/browser-rum"] as rumSdk
  [Logs SDK "@datadog/browser-logs (optional, separate package)"] as logsSdk
}

package "Backend Service" {
  [APM Agent "Reads traceparent + x-datadog-* headers from incoming requests, creates Spans"] as apmAgent
}

package "DataDog Platform" {
  [RUM Intake "/api/v2/rum"] as rumIntake
  [Logs Intake "/api/v2/logs"] as logsIntake
  [APM Intake] as apmIntake
  [Correlation Engine "Joins three signals by shared keys: session_id, view.id, trace_id"] as correlator
}

Rel(rumSdk, apmAgent, "HTTP request with injected traceparent + x-datadog-* headers")
Rel(apmAgent, apmIntake, "Spans (HTTPS POST)", "async")
Rel(rumSdk, rumIntake, "RUM Events (NDJSON via HTTPS POST)", "async")
Rel(logsSdk, logsIntake, "Log Events (HTTPS POST)", "async")

Rel(rumIntake, correlator, "session.id + view.id + _dd.trace_id")
Rel(logsIntake, correlator, "session_id + view.id")
Rel(apmIntake, correlator, "trace_id + span_id")

note right of correlator
Correlation keys:
- session.id + view.id (co-initialized SDKs)
- ResourceEvent._dd.trace_id = Span.trace_id
end note

@enduml
```

**Three correlation mechanisms:**
1. **RUM ↔ Logs**: shared `session.id` + `view.id` — set by co-initializing both SDKs in the same app
2. **RUM ↔ Traces**: `ResourceEvent._dd.trace_id` = `Span.trace_id` — SDK injects headers into outgoing HTTP requests, backend APM agent reads them
3. **Logs ↔ Traces**: no direct frontend link; correlated server-side via chain `Log.session_id` → `ResourceEvent.session_id` → `ResourceEvent._dd.trace_id` → `Span.trace_id`

### Telemetry content example
``` json
{
  "os": {
    "name": "Linux"
  },
  "session": {
    "is_replay_available": false,
    "ip": "35.187.115.13",
    "useragent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) HeadlessChrome/92.0.4512.0 Safari/537.36",
    "retention_reason": "rum_retention_filter",
    "id": "1f792971-b4c8-45d7-bef1-34a61beee752",
    "has_replay": true,
    "matching_retention_filter": {
      "name": "Sessions",
      "id": "default_sessions"
    },
    "type": "user",
    "plan": "replay",
    "has_full_snapshot": false
  },
  "type": "view",
  "geo": {
    "continent": "Europe",
    "country": "Belgium",
    "as": {
      "domain": "google.com",
      "name": "Google LLC",
      "type": "hosting"
    },
    "country_iso_code": "BE",
    "city": "Brussels",
    "latitude": 50.85045,
    "continent_code": "EU",
    "country_subdivision_iso_code": "BE-BRU",
    "location": [
      4.34878,
      50.85045
    ],
    "country_subdivision": "Brussels Capital",
    "longitude": 4.34878
  },
  "view": {
    "load_event": 24608900000,
    "long_task": {
      "count": 50
    },
    "cumulative_layout_shift": 0.001,
    "error": {
      "count": 0
    },
    "dom_content_loaded": 24486700000,
    "time_spent": 64810000000,
    "first_contentful_paint": 40632200000,
    "first_byte": 636900000,
    "url_path_group": "/",
    "loading_time": 39094000000,
    "action": {
      "count": 1
    },
    "id": "dd01d65f-1279-49a6-b158-255387796b94",
    "url_host": "lab-host-80-ja4gmknx3xfh.env.play.instruqt.com",
    "url_path": "/",
    "is_active": false,
    "in_foreground_periods": [
      {
        "duration": 41204000000,
        "start": 23606000000
      }
    ],
    "dom_interactive": 2667400000,
    "resource": {
      "count": 22
    },
    "frustration": {
      "count": 0
    },
    "largest_contentful_paint": 40632200000,
    "dom_complete": 24608700000,
    "url": "https://lab-host-80-ja4gmknx3xfh.env.play.instruqt.com/",
    "url_scheme": "https",
    "performance": {
      "fcp": {
        "timestamp": 40632200000
      },
      "lcp": {
        "timestamp": 40632200000
      },
      "cls": {
        "score": 0.001
      }
    },
    "name": "/",
    "url_domain": "play.instruqt.com",
    "loading_type": "initial_load"
  },
  "application": {
    "name": "Storedog",
    "short_name": "storedog",
    "id": "d5f61d4f-8012-4519-823a-ff08310434e6"
  },
  "profiling": {
    "has_profile": false
  },
  "usr": {
    "full_name": "Eimile Kenward",
    "ip_address": "67.163.144.12",
    "id": "3fd8dd06-4e20-4bbf-b21f-eef19834da48",
    "email": "ekenward3@biglobe.ne.jp"
  },
  "service": "store-frontend",
  "browser": {
    "name": "HeadlessChrome",
    "version": "92.0.4512",
    "version_major": "92"
  },
  "context": {
    "cart_status": {
      "cartTotal": 0
    }
  },
  "device": {
    "name": "Other",
    "type": "Desktop"
  }
}
```


### Session Replay Technology

There is no W3C standard, no OpenTelemetry signal, and no formal data contract for session replays — it is a RUM-specific telemetry type with no equivalent in backend observability. Web and mobile use fundamentally different recording technologies.

**Web Replay — DOM mutation recording:**

1. **Initial snapshot** — SDK serializes the entire DOM tree into a JSON structure (each node → id, tagName, attributes, childNodes, textContent)
2. **Incremental mutations** — SDK subscribes to [MutationObserver](https://developer.mozilla.org/en-US/docs/Web/API/MutationObserver) (W3C standard browser API) and records every DOM change: node additions/removals, attribute changes, text changes
3. **Input/interaction capture** — mouse position, clicks, scroll position, viewport resize, input values (masked), touch events — recorded with timestamps
4. **Replay** — player reconstructs a virtual DOM from the snapshot, applies mutations in sequence, reproducing the visual state at any point in time

**[rrweb](https://github.com/rrweb-io/rrweb)** (MIT license) is the de-facto open-source standard for web replay. Its JSON event schema: `FullSnapshot` (serialized DOM), `IncrementalSnapshot` (mutations, mouse, scroll, input), `Meta` (viewport, URL). Each event: `{ type, data, timestamp }`. ~10-50 KB/s compressed.

**Mobile Replay — screenshot or view hierarchy capture:**

Mobile platforms have no DOM and no MutationObserver equivalent. Two approaches exist:

1. **Screenshot-based** (DataDog Mobile Session Replay). SDK periodically captures screen images (typically 1-2 fps) and composites them with touch event overlays. Pros: works with any UI framework. Cons: high data volume (~100-500 KB/s), no element-level interaction with replay, privacy masking must happen at capture time (image-level redaction).
2. **View hierarchy serialization** (Sentry experimental). SDK traverses the native view tree (UIView on iOS, View on Android) and serializes position, size, type, and text content — structurally similar to DOM serialization but for native views. Pros: lower data volume, element-level masking possible. Cons: framework-dependent (breaks with custom renderers, games, Flutter), less mature.

Mobile replay is significantly less mature than web: DataDog GA since 2023, Sentry experimental, no other engine offers production-ready mobile replay. No open-source standard equivalent to rrweb exists for mobile.

**Vendor implementations:**

| Tool | Platform | Recorder | Format | Transport |
|------|----------|----------|--------|-----------|
| Sentry, Highlight.io, PostHog | Web | rrweb | rrweb JSON schema | HTTP POST |
| DataDog | Web | Custom MutationObserver | Proprietary | HTTP POST |
| DataDog | Mobile | Screenshot capture (1-2 fps) | Proprietary | HTTP POST |
| Sentry | Mobile | View hierarchy serialization (experimental) | Proprietary | HTTP POST |
| LogRocket, FullStory | Web | Custom MutationObserver | Proprietary | HTTP POST |
| OpenReplay | Web | Custom DOM recorder (~25KB) | Proprietary | WebSocket |
| Dynatrace, New Relic, Splunk | Web | Proprietary | Proprietary | HTTP POST |

**Implication for our system:** web replay uses [rrweb](https://github.com/rrweb-io/rrweb) (open-source). Mobile replay has no open-source option — screenshot capture is the only production-ready approach. The Replay Assembler must support two structurally different formats or separate pipelines.

### RUM Metrics Reference

#### Web Vitals (Google-defined, measured by all engines)

| Metric | Full Name | What It Measures | Formula / How Measured | Good Threshold | Source |
|--------|-----------|-----------------|----------------------|----------------|--------|
| **LCP** | Largest Contentful Paint | Time until the largest visible content element (image, text block, video) finishes rendering in the viewport | `performance.getEntriesByType('largest-contentful-paint')[last].startTime` relative to navigation start | < 2.5s | [web.dev/lcp](https://web.dev/articles/lcp) |
| **FID** | First Input Delay | Delay between user's first interaction (click, tap, key press) and the browser's ability to begin processing the event handler | `event.processingStart - event.startTime` from PerformanceEventTiming API | < 100ms | [web.dev/fid](https://web.dev/articles/fid) |
| **INP** | Interaction to Next Paint | Worst-case responsiveness across all interactions during the page lifecycle; replaced FID as Core Web Vital in March 2024 | Max of all `(event.processingEnd - event.startTime) + presentationDelay` for click/tap/keyboard events, using 98th percentile if >50 interactions | < 200ms | [web.dev/inp](https://web.dev/articles/inp) |
| **CLS** | Cumulative Layout Shift | Visual stability — total of unexpected layout shift scores throughout the page lifecycle | Sum of `impact_fraction × distance_fraction` for each layout shift not preceded by user input within 500ms; reported as max session window (1s cap, 5s gap) | < 0.1 | [web.dev/cls](https://web.dev/articles/cls) |
| **FCP** | First Contentful Paint | Time until the first piece of DOM content (text, image, canvas) is rendered | `performance.getEntriesByType('paint').find(e => e.name === 'first-contentful-paint').startTime` | < 1.8s | [web.dev/fcp](https://web.dev/articles/fcp) |
| **TTFB** | Time to First Byte | Time from navigation start until the first byte of the HTML response is received by the browser | `performance.getEntriesByType('navigation')[0].responseStart` | < 800ms | [web.dev/ttfb](https://web.dev/articles/ttfb) |

#### Navigation & Load Timing Metrics

| Metric | What It Measures | Formula / How Measured | Source |
|--------|-----------------|----------------------|--------|
| **DOM Interactive** | Time until HTML is parsed and DOM is ready for JS interaction | `PerformanceNavigationTiming.domInteractive` | [MDN Navigation Timing](https://developer.mozilla.org/en-US/docs/Web/API/PerformanceNavigationTiming) |
| **DOM Content Loaded** | Time until HTML parsed and deferred scripts executed | `PerformanceNavigationTiming.domContentLoadedEventEnd` | [MDN Navigation Timing](https://developer.mozilla.org/en-US/docs/Web/API/PerformanceNavigationTiming) |
| **Load Event** | Time until all resources (images, stylesheets) are loaded | `PerformanceNavigationTiming.loadEventEnd` | [MDN Navigation Timing](https://developer.mozilla.org/en-US/docs/Web/API/PerformanceNavigationTiming) |
| **DNS Lookup** | DNS resolution duration | `domainLookupEnd - domainLookupStart` | [MDN Navigation Timing](https://developer.mozilla.org/en-US/docs/Web/API/PerformanceNavigationTiming) |
| **TCP Connect** | TCP connection setup duration (includes TLS if HTTPS) | `connectEnd - connectStart` | [MDN Navigation Timing](https://developer.mozilla.org/en-US/docs/Web/API/PerformanceNavigationTiming) |
| **Redirect Duration** | Time spent in HTTP redirects | `redirectEnd - redirectStart` | [MDN Navigation Timing](https://developer.mozilla.org/en-US/docs/Web/API/PerformanceNavigationTiming) |

#### Mobile Vitals (no industry standard — vendor-defined)

Unlike Web Vitals, there is no Google-equivalent standard for mobile performance metrics. Each vendor defines its own set. The metrics below represent the common denominator observed across DataDog, Dynatrace, Sentry, and New Relic mobile SDKs.

| Metric | What It Measures | How Measured | Good Threshold | Engines |
|--------|-----------------|-------------|----------------|---------|
| **Cold Start Time** | Time from process creation to first frame rendered. User launched the app from scratch (no process in memory). | Android: `Process.getStartUptimeMillis()` to first `onResume()`. iOS: process start to `applicationDidBecomeActive` + first `viewDidAppear`. | < 1s (Android), < 2s (iOS) | DataDog, Dynatrace, Sentry, New Relic |
| **Warm Start Time** | Time from activity re-creation to first frame. Process was alive but activity was destroyed (e.g., back navigation). | Android: `onRestart()` to `onResume()`. iOS: similar to cold start but without process creation overhead. | < 500ms | DataDog, Dynatrace, New Relic |
| **Hot Start Time** | Time to bring app from background to foreground. Process and activity are alive. | Android: `onStart()` to `onResume()`. iOS: `applicationWillEnterForeground` to `applicationDidBecomeActive`. | < 200ms | DataDog, Dynatrace |
| **Slow Frames** | Percentage of frames that took longer than 16ms to render (below 60fps threshold), causing visible jank. | Android: `FrameMetrics` API or Choreographer callback. iOS: `CADisplayLink` frame duration monitoring. | < 5% of frames | DataDog, New Relic |
| **Frozen Frames** | Frames that took longer than 700ms to render — the UI appears completely frozen to the user. | Same measurement as slow frames but with 700ms threshold. | 0 | DataDog, Sentry, New Relic |
| **ANR Rate** | Percentage of sessions with Application Not Responding events (main thread blocked beyond threshold). | Android: 5s main thread block detected by watchdog thread. iOS: watchdog termination (no direct API — inferred from session gaps or MetricKit). | 0 | DataDog, Sentry, New Relic |
| **Memory Usage** | Peak and average memory consumption during session. High memory correlates with OOM kills. | Android: `Runtime.getRuntime().totalMemory()`. iOS: `os_proc_available_memory()` or `task_info`. | App-specific | Dynatrace, New Relic |
| **Battery Impact** | CPU usage and energy consumption attributed to the app. | iOS: MetricKit `MXCPUMetric`. Android: `BatteryManager` + CPU time per process. | App-specific | Dynatrace (iOS only) |

#### Vendor-Specific Metrics

| Metric | Vendor | What It Measures | Formula / How Measured | Source |
|--------|--------|-----------------|----------------------|--------|
| **Visually Complete** | Dynatrace | Time until viewport stops changing visually | Measured via periodic viewport screenshot comparison (pixel diff); time when diff drops to zero | [Dynatrace Visually Complete](https://docs.dynatrace.com/docs/platform-modules/digital-experience/web-applications/analysis/waterfall-analysis) |
| **Speed Index** | Dynatrace | Average time at which visible parts of the page are displayed; lower = faster perceived load | Integral of `(1 - visual_progress(t))` over time; computed from visual completeness curve | [Dynatrace Speed Index](https://docs.dynatrace.com/docs/platform-modules/digital-experience/web-applications/analysis/waterfall-analysis) |
| **Apdex** | Dynatrace, New Relic | User satisfaction score (0–1) based on response time thresholds | `(satisfied_count + 0.5 × tolerating_count) / total_count` where satisfied < T, tolerating < 4T, frustrated ≥ 4T | [Dynatrace Apdex](https://docs.dynatrace.com/docs/platform-modules/digital-experience/web-applications/analysis/apdex) |
| **Long Task** | DataDog | Browser main thread blocked >50ms, causing UI jank | Captured via `PerformanceObserver` for `longtask` entries; records duration and attribution | [DataDog Long Tasks](https://docs.datadoghq.com/real_user_monitoring/browser/data_collected/#long-task) |
| **Frustration Count** | DataDog | Number of frustration signals (rage clicks, dead clicks, error clicks) per action/session | Count of interactions classified as `rage_click` (≥3 clicks in <1s), `dead_click` (no DOM/network effect), `error_click` (click followed by error) | [DataDog Frustration Signals](https://docs.datadoghq.com/real_user_monitoring/frustration_signals/) |
| **Crash-Free Rate** | Sentry | Percentage of sessions that did not end in a crash | `(sessions_exited / sessions_total) × 100%` | [Sentry Release Health](https://docs.sentry.io/product/releases/health/) |

## 6. Data Model

### 1. Design Decisions

Based on the analysis of 12 reference engines (§3) and 9 scenarios (§4), the following design decisions guide entity classification:

**Catalog entity vs. telemetry attribute.** An entity should be promoted to a catalog entity when:
- It has its own lifecycle independent of individual telemetry events (e.g., an Application exists regardless of whether sessions are active)
- It serves as a grouping/aggregation dimension for metrics and alerts
- It participates in topology relationships (dependencies, containment)
- Multiple telemetry types reference it

Entities that remain as telemetry attributes:
- Numeric measurements (Web Vitals for web, Mobile Vitals for mobile, action duration, resource timing) — these are attributes on Events, not a separate telemetry type (§5). Web and mobile metrics are not comparable and must be stored/aggregated separately per platform
- User identity (enrichment attribute on session, not a managed entity)
- Device/browser/OS context (attributes on session or event, not catalog entities)

**Alignment with existing data model.** The existing [data-model.md](../observability-catalog/data-model/data-model.md) already defines a RUM Layer with `Application`, `Module`, and `View` stubs. This data model expands those stubs based on scenarios §4.1–§4.9 and adds session-level, error-level, and module-versioning entities. Application connects to backend services via a dedicated `ApplicationDependency` entity (separate from `ServiceDependency` — no polymorphism). ApplicationDependency supports optional View-level granularity for View→ServerAPI traceability.

### 2. Data Model

```plantuml
@startuml
skinparam linetype ortho
title RUM Layer — Data Model

package "RUM Layer" {

    class Application {
        identity: applicationIdentity
        name: string
        platform: Enum {WEB, IOS, ANDROID}
    }

    class AppVersion {
        identity: appVersionIdentity
        version: string
        releaseDate: timestamp [0..1]
    }

    class Module {
        identity: moduleIdentity
        name: string
        type: Enum {MICRO_FRONTEND, FEATURE_LIBRARY, NATIVE_FRAMEWORK}
    }

    class ModuleVersion {
        identity: moduleVersionIdentity
        version: string
    }

    class View {
        identity: viewIdentity
        name: string
        route: string [0..1]
        type: Enum {PAGE_LOAD, ROUTE_CHANGE, SCREEN}
        .. web metrics (attributes on view events) ..
        lcp, inp, cls, fcp, ttfb: double [0..1]
        .. mobile metrics (attributes on view events) ..
        coldStartTime, slowFrameRate, frozenFrames: double [0..1]
    }

    class UserAction {
        identity: actionIdentity
        name: string
        type: Enum {CLICK, TAP, SCROLL, INPUT, CUSTOM}
        captureMode: Enum {AUTO, MANUAL}
    }

    class ErrorGroup {
        identity: errorGroupIdentity
        fingerprint: string
        type: Enum {JS_EXCEPTION, HTTP_ERROR, NATIVE_CRASH, CUSTOM}
        firstSeen: timestamp
        message: string
    }
}

note as N1
    <b>Telemetry-only entities</b> (not in catalog):
    * <b>Session</b> — runtime aggregate of views/actions/errors;
      identified by sessionId attribute on telemetry events.
      Attributes: sessionId, userId, startTime, endTime,
      inactivityTimeout, status {ACTIVE, EXITED, CRASHED, ABNORMAL}
    * <b>SessionReplay</b> — DOM recording segments
      linked to session via sessionId
    * <b>ResourceLoad</b> — individual XHR/fetch/image loads;
      attributes on span: url, method, statusCode,
      duration, transferSize
    * <b>Breadcrumb</b> — pre-error action log;
      attribute on error event
    * <b>Web Vitals</b> — LCP, FID, INP, CLS, FCP, TTFB;
      numeric attributes on view telemetry
    * <b>Device/Browser/OS</b> — context attributes
      on session telemetry
    * <b>FrustrationSignal</b> — rage click, dead click,
      error click, thrashed cursor, form abandonment;
      attributes on action telemetry with type enum
      and frustrationScore (0-100) on session
    * <b>FeatureFlagEvaluation</b> — flag name, variant,
      timestamp; attribute on all subsequent events
      within the session after evaluation
end note

' ── Containment relationships ──
Application "1" o-d- "0..*" AppVersion
Application "1" o-d- "0..*" Module
Module "1" o-d- "0..*" ModuleVersion
Application "1" o-d- "0..*" View
View "1" o-d- "0..*" UserAction

' ── Cross-entity references ──
ErrorGroup "0..*" --> "1" Application
ErrorGroup "0..*" --> "0..1" AppVersion : firstSeenIn
ErrorGroup "0..*" --> "0..1" View : triggeredIn

' ── Versioning ──
AppVersion "0..*" --> "0..*" ModuleVersion : includes

class ApplicationDependency {
    application: ApplicationId
    service: ServiceId
    view: ViewId [0..1]
    toServerAPI: ServerAPIId [0..1]
    type: DependencyType
}

package "APM Layer (external)" as APM <<Rectangle>> {
    class Service
    class ServerAPI
    class BusinessTransaction
    abstract class Operation
    class ServiceOperation
    class FrontendOperation
    Operation <|-- ServiceOperation
    Operation <|-- FrontendOperation
}

' ── RUM-to-APM dependency (persisted) ──
Application "1" --> "0..*" ApplicationDependency
ApplicationDependency "0..*" --> "1" Service : to
ApplicationDependency "0..*" --> "0..1" ServerAPI : toServerAPI
ApplicationDependency "0..*" --> "0..1" View : view
FrontendOperation "0..*" --> "0..1" Application
FrontendOperation "0..*" --> "0..1" View
FrontendOperation "0..*" --> "0..1" UserAction

note right of ApplicationDependency
    Persisted catalog edge.
    Discovered by Trace Assembler.
    Separate from ServiceDependency.
    Optional view for View→API granularity.
end note

@enduml
```

### 3. Entity Descriptions

#### Catalog Entities

| Entity            | Description                                                                                                                                                                                                                                                                                                                                                                      | Primary Key                                                                                                             | Discovery                                                                                                                                                                                                                                                                                                                                                                                                   |
|-------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Application**   | Client-side application (web or mobile). Top-level RUM entity that groups all frontend telemetry. Connects to backend services via `ApplicationDependency` (separate from `ServiceDependency` — no polymorphism). Already defined in [data-model.md](../observability-catalog/data-model/data-model.md).                                                                                              | (`name`, `platform`) — compound natural key. "Banking App" on iOS and Android are separate entities.                    | **Explicit.** Defined in SDK initialization config (`applicationId`, `service`, `platform`). Must be pre-configured before telemetry flows.                                                                                                                                                                                                                                                                 |
| **AppVersion**    | A released version of an Application. Enables version-scoped analysis: error rates, performance regression, crash-free rates per version. All telemetry events carry `appVersion` as an attribute; this entity aggregates those into a catalog record.                                                                                                                           | (`applicationIdentity`, `version`)                                                                                      | **Semi-automatic.** Version string is set explicitly in SDK config (`version: '2.4.0'`). Catalog entry is auto-created on backend when first telemetry with a new version value arrives.                                                                                                                                                                                                                    |
| **Module**        | A logical sub-component of an Application (e.g., "Checkout Module", "Profile Module"). Independently deployable unit: micro-frontend, feature library, or native framework (§4.7). Errors, performance metrics, and user actions are attributed to the owning module. No engine has a first-class module entity — pattern is separate RUM app per module or custom `module` tag. | (`applicationIdentity`, `name`)                                                                                         | **Explicit.** Requires manual definition — either a separate SDK instance per module or a custom `module` attribute in instrumentation code. No engine auto-discovers module boundaries.                                                                                                                                                                                                                    |
| **ModuleVersion** | A released version of a Module. Allows detecting that a problem is isolated to a specific module version within a broader app release. Linked to AppVersion via a many-to-many `includes` relationship.                                                                                                                                                                          | (`moduleIdentity`, `version`)                                                                                           | **Semi-automatic.** Version set explicitly per module in SDK config or build pipeline. Catalog entry auto-created on first observation. AppVersion↔ModuleVersion mapping requires explicit build manifest or CI/CD integration.                                                                                                                                                                             |
| **View**          | A named page, screen, or route within an Application. For web: URL pattern or route name (e.g., `/users/:id`). For mobile: screen/activity name. Web Vitals and load metrics are aggregated per View. SPA route changes create new View instances.                                                                                                                               | (`applicationIdentity`, `name`) — view name is the parameterized route or screen name, not the raw URL with parameters. | **Automatic.** SDKs detect page loads via Navigation Timing API and SPA route changes via History API interception. URL parameterization (`/users/123` → `/users/:id`) is auto-applied by most engines (DataDog, Dynatrace) or configurable via grouping rules. Mobile: screen names captured from Activity/Fragment/ViewController lifecycle.                                                              |
| **UserAction**    | A named, repeatable type of user interaction within a View (e.g., "click on Submit Order"). Represents the action template, not individual occurrences. Individual occurrences are telemetry spans with timing attributes. Enables per-action-type aggregation (p95 duration, error rate).                                                                                       | (`viewIdentity`, `name`, `type`)                                                                                        | **Automatic + manual.** Click/tap actions auto-detected via DOM event listeners; action name derived from element text, `aria-label`, or `data-dd-action-name` attributes. Custom/business actions (e.g., "checkout completed") require manual `addAction()` API calls. Autocapture tools (FullStory, PostHog) capture all interactions without any manual code.                                            |
| **ErrorGroup**    | A deduplicated group of similar errors identified by stack trace fingerprint. Aggregates individual error occurrences across sessions. Tracks first/last seen, occurrence count, affected user count. Links to Application, optionally to the AppVersion where first seen and the View where triggered.                                                                          | (`applicationIdentity`, `fingerprint`)                                                                                  | **Fully automatic.** Web: captured via `window.onerror`, unhandled promise rejections, HTTP error status codes. Mobile: managed exceptions, native crashes (signal handlers — reported on next app launch), ANR. Grouping into ErrorGroups performed automatically on backend — JS errors by stack trace fingerprinting, native crashes by symbolicated frame fingerprinting (requires symbol/dSYM upload). |

#### Telemetry-Only Entities (attributes on events, not in catalog)

| Entity                    | Why Not Catalog                                                                                                                                                                                                                                                                                                                                                                                                                 | Key Attributes                                                                                                                                                       | Carried On                                                                                                |
|---------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------|
| **Session**               | Ephemeral runtime aggregate — created and destroyed during user activity. High cardinality (millions per day). No lifecycle management needed. **Web:** bounded by inactivity timeout (15-30 min) + max duration (4 hr), tab-based. **Mobile:** bounded by app lifecycle (foreground/background transitions), may have gaps (app backgrounded, OS kills process), telemetry may arrive delayed/out-of-order after reconnection. | `sessionId`, `userId`, `startTime`, `endTime`, `status` {ACTIVE, EXITED, CRASHED, ABNORMAL}, `inactivityTimeout`, `maxDuration`, `platform` {WEB, IOS, ANDROID}      | All RUM telemetry events as a grouping attribute                                                          |
| **SessionReplay**         | Recording segment linked to a session. Storage artifact, not a topology entity. **Web:** DOM mutation format (rrweb JSON). **Mobile:** screenshot sequence or view hierarchy serialization — structurally different format requiring separate storage/replay pipeline.                                                                                                                                                          | `sessionId`, `segmentIndex`, `startTime`, `endTime`, `format` {DOM_MUTATIONS, SCREENSHOTS, VIEW_HIERARCHY}                                                           | Separate replay storage, linked via `sessionId`                                                           |
| **ResourceLoad**          | Individual HTTP request or resource fetch. High cardinality, no lifecycle. Represented as spans within traces.                                                                                                                                                                                                                                                                                                                  | `url`, `method`, `statusCode`, `duration`, `transferSize`, `type` {XHR, FETCH, SCRIPT, IMAGE, CSS}                                                                   | Trace spans                                                                                               |
| **Breadcrumb**            | Pre-error chronological log entry. Attached to error events as context, not independently queryable.                                                                                                                                                                                                                                                                                                                            | `timestamp`, `category` {UI, HTTP, CONSOLE, NAVIGATION}, `message`, `data`                                                                                           | Error event payload                                                                                       |
| **Performance Vitals**    | Numeric measurements per view load. Attributes on view telemetry, aggregated via View catalog entity. **Web:** LCP, INP, CLS, FCP, TTFB (Google-standardized). **Mobile:** cold/warm/hot start time, slow frame rate, frozen frame count, ANR duration, memory usage (vendor-defined, no standard). Web and mobile metrics are not comparable and must be aggregated separately.                                                | Web: `lcp`, `inp`, `cls`, `fcp`, `ttfb`. Mobile: `coldStartTime`, `warmStartTime`, `slowFrameRate`, `frozenFrameCount`, `memoryUsage` (all numeric)                  | View load / screen load telemetry events                                                                  |
| **Device/Browser/OS**     | Context attributes for segmentation. Not managed entities — derived from User-Agent and SDK context.                                                                                                                                                                                                                                                                                                                            | `browser`, `browserVersion`, `os`, `osVersion`, `deviceType`, `screenResolution`                                                                                     | Session and event attributes                                                                              |
| **FrustrationSignal**     | Individual occurrence of user frustration. High cardinality, ephemeral. Aggregated per UserAction and per session. Not a catalog entity because it describes an event characteristic, not a reusable template.                                                                                                                                                                                                                  | `type` {RAGE_CLICK, DEAD_CLICK, ERROR_CLICK, THRASHED_CURSOR, FORM_ABANDONMENT}, `timestamp`, `elementSelector`, `frustrationScore` (0-100, session-level aggregate) | Action telemetry events. Session-level `frustrationScore` is a computed aggregate.                        |
| **FeatureFlagEvaluation** | Record of a feature flag evaluation within a session. Enables scoping RCA to a specific flag variant. Not a catalog entity because flags are managed in an external system (LaunchDarkly, PostHog flags); RUM only records the evaluation result.                                                                                                                                                                               | `flagName`, `variant`, `evaluationTimestamp`                                                                                                                         | All subsequent telemetry events within the session after evaluation. PostHog records as event properties. |
| **AppState Snapshot**     | Snapshot of application state (Redux/Vuex/NgRx store) at a point in time. Enables debugging state-related issues. Captured by LogRocket, not by traditional RUM engines.                                                                                                                                                                                                                                                        | `stateTree` (serialized JSON), `timestamp`, `actionType` (Redux action that caused the transition)                                                                   | Attached to session replay timeline                                                                       |

### 4. RUM-to-APM Correlation

| Correlation                           | Mechanism                                                                                                                                                       | Notes                                                                                                                            |
|---------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------|
| **Application → Service**             | Persisted via `ApplicationDependency` entity (separate from `ServiceDependency`). Discovered by Trace Assembler from distributed traces — frontend spans carry `applicationId`, backend spans carry `serviceId`, joined by shared `traceId`. Optional `view` and `toServerAPI` fields provide View→ServerAPI granularity. | ServiceDependency remains purely Service→Service (no polymorphism). ApplicationDependency supports two granularities: app-level (view=null) and view-level (view set).  |
| **User Action → Backend Trace**       | RUM SDK injects trace context headers (W3C `traceparent` or vendor-specific) into outgoing HTTP requests from a UserAction. Backend spans inherit the trace ID. | Correlation is at telemetry level (traceId attribute), not at catalog level. No catalog relationship needed.                     |
| **Application → BusinessTransaction** | BT DAG can include `FrontendOperation` nodes that reference Application, View, and UserAction. Frontend and backend operations interleave in the DAG via Operation inheritance (abstract `Operation` → `ServiceOperation` / `FrontendOperation`). | FrontendOperation carries `incomingAppDep` → ApplicationDependency. ServiceOperation after FrontendOperation uses `incomingAppDep`; ServiceOperation after ServiceOperation uses `incomingDep` → ServiceDependency. |
| **Session → BusinessTransaction**     | A session may involve multiple BTs (login, browse, purchase). Correlation is via shared traceId on action telemetry within the session.                         | No catalog relationship. Session is telemetry-only; BT correlation reconstructed from traces sharing sessionId + bt-instance-id. |
| **ErrorGroup → Service**              | A frontend ErrorGroup caused by a backend failure (HTTP 5xx) can be correlated to the failing Service via the error's traceId linking to backend spans.         | Indirect — resolved at analysis time by joining error traceId with backend trace data. Not a catalog relationship.               |

## 7. RUM Architecture Overview

```plantuml
@startuml
skinparam linetype ortho
skinparam packageStyle rectangle
skinparam defaultFontSize 11
skinparam nodesep 40
skinparam ranksep 50
top to bottom direction
title RUM Domain — Telemetry Processing Architecture

' ============ ROW 1: CLIENT ============

package "1. Client Layer" as CL {
    component "Web SDK" as WSDK
    component "Mobile SDK" as MSDK
    WSDK -[hidden]r- MSDK
}

' ============ ROW 2: TRANSPORT ============

package "2. Transport" as TR {
    queue "Logs\n(events inside)" as QL
    queue "Traces" as QT
    queue "Replays" as QR
    QL -[hidden]r- QT
    QT -[hidden]r- QR
}

' ============ ROW 3: PROCESSING ============

package "3. Backend Processing" as BPL {
    component "Log\nProcessor" as LP
    component "Event\nProcessor" as EP
    component "Metric\nExtractor" as ME
    component "Trace\nAssembler" as TA
    component "Replay\nAssembler" as RA
    LP -[hidden]r- EP
    EP -[hidden]r- ME
    ME -[hidden]r- TA
    TA -[hidden]r- RA
}

' ============ ROW 4: STORAGE ============

package "4. Storage Layer" as SL {
    database "Logs" as LS
    database "Events" as ES
    database "Metrics" as MS
    component "Catalog\nStore" as CS
    database "Traces" as TrS
    database "Replays" as RS
    LS -[hidden]r- ES
    ES -[hidden]r- MS
    MS -[hidden]r- CS
    CS -[hidden]r- TrS
    TrS -[hidden]r- RS
}

' ============ ROW 5: APM ============

component "5. APM Layer (external)" as APM

' ============ ROW 6: ANALYSIS ============

package "6. Analysis & RCA" as AL {
    component "Dimensional\nAnalysis" as DA
    component "Version\nComparison" as VC
    component "Impact\nQuantification" as IQ
    component "Causal\nChain" as CC
    DA -[hidden]r- VC
    VC -[hidden]r- IQ
    IQ -[hidden]r- CC
}

' ============ PRIMARY DATA FLOW (solid) ============

CL -d-> QL
CL -d-> QT
CL -d-> QR

QL -d-> LP
QT -d-> TA
QR -d-> RA

LP -d-> LS
LP -r-> EP : "events"
EP -d-> ES
EP -r-> ME : "attributes"
ME -d-> MS
TA -d-> TrS
RA -d-> RS

' ============ CATALOG DISCOVERY (dotted) ============

EP ..> CS : "entities"
TA ..> CS : "dependencies"

' ============ APM CORRELATION ============

TA -d-> APM : "span join"

' ============ TO ANALYSIS ============

SL -d-> AL
APM -d-> AL

@enduml
```

### Module Descriptions

**1. Client Layer.** RUM SDKs running on the user's device — in the browser or inside a mobile application. The SDK hooks into platform APIs to capture telemetry without requiring changes to application business logic. Both SDKs produce three independent telemetry channels: Logs, Traces, and Session Replays.

Logs serve as the **transport envelope for events**. Every user action, view load, error, session lifecycle signal, and performance measurement is emitted as a structured log record. Two event types are carried inside logs:
- **Regular Event** — view load, user action, session start/end, performance measurement (Web Vitals, Mobile Vitals). Has a standard attribute set: `type`, `timestamp`, `sessionId`, `viewId`, `actionType`, numeric metric attributes.
- **Error** — a subtype of event with additional structure for stacktrace storage: `error.message`, `error.stack` (JS) or `error.threads` + `error.binary_images` (native crash), `error.type`, `error.handling` (handled/unhandled). Requires symbolication on the backend for native crashes.

- **Web SDK.** JavaScript library (`@datadog/browser-rum`, `@sentry/browser`, `@grafana/faro-web-sdk`, or similar). Hooks into Navigation Timing API and PerformanceObserver for page load and Web Vitals, MutationObserver for session replay, `window.onerror` and `unhandledrejection` for error capture, DOM event listeners for user action tracking, and XHR/fetch interceptors for trace context injection (W3C `traceparent` header).
- **Mobile SDK.** Native library (iOS/Android) or cross-platform wrapper (React Native, Flutter). Hooks into Activity/Fragment/ViewController lifecycle for screen tracking, signal handlers for native crash reporting, main thread watchdog for ANR detection, and network interceptors for trace context propagation. Produces structurally different telemetry: screen loads instead of page loads, native crashes instead of JS exceptions, app startup metrics instead of Web Vitals, screenshot-based replays instead of DOM mutations.

**2. Transport.** Three independent channels carry telemetry from the client to the backend:
- **Logs channel** — primary channel carrying structured log records with events (regular + errors) inside. Batched and compressed via HTTP POST.
- **Traces channel** — frontend spans (page load, XHR/fetch) with trace context for distributed tracing.
- **Replays channel** — session replay data (DOM mutations for web, screenshots for mobile). May stream via WebSocket or chunked HTTP for lower latency.

SDKs apply client-side sampling, PII masking (`beforeSend` callbacks), and compression before transmission. **Mobile-specific:** SDKs buffer all channels locally (SQLite, file system) during offline periods and transmit on connectivity restore. Crash error logs are written to disk by signal handlers and sent on next app launch — the backend must handle delayed, out-of-order arrival.

**3. Backend Processing.** Five processors organized as two parallel tracks with an internal processing chain on the log track:

- **Log Processor.** Gateway processor — first to receive log records from the client. Parses each log record and classifies it: (a) **regular event** — extracts and routes to Event Processor; (b) **error event** — detects stacktrace structure, performs symbolication for native mobile crashes (requires symbol/dSYM upload), routes to Event Processor with error subtype tag; (c) **plain log** — console output, breadcrumbs, navigation breadcrumbs — enriches with context (`sessionId`, `viewId`, `actionId`), applies PII scrubbing, indexes for full-text search, and stores directly. Outputs: extracted events → Event Processor, plain logs → Log Store.
- **Event Processor.** Downstream of Log Processor. Receives categorized events (regular + errors) and performs: error grouping (by stack trace fingerprint for JS errors, by symbolicated frame fingerprint for native crashes), session assembly (aggregating events by `sessionId` into session records — handling mobile session gaps from background/kill), view name parameterization (`/users/123` → `/users/:id` for web; Activity/ViewController class name mapping for mobile), frustration scoring (rage/dead/error clicks → session-level score, web-only), and catalog entity discovery (auto-creating View, UserAction, ErrorGroup catalog entries on first observation). Outputs: grouped events → Event Store, discovered entities → Catalog Store, event attributes → Metric Extractor.
- **Metric Extractor.** Downstream of Event Processor. Receives enriched event attributes and aggregates them into time-series: percentiles (p50/p75/p95/p99), rates (error rate, throughput), and derived scores (Apdex, crash-free rate). **Maintains separate metric models per platform:** Web Vitals (LCP, INP, CLS) for web views, Mobile Vitals (cold start time, slow/frozen frames, ANR rate) for mobile screens — not comparable, cannot be mixed. Maintains baselines per platform for anomaly detection. Outputs: aggregated time-series → Metric Store.
- **Trace Assembler.** Parallel track. Joins frontend spans (page load, XHR/fetch) with backend APM spans using shared `traceId`. Produces end-to-end distributed traces spanning from user click through API gateway, microservices, and databases. Discovers `ApplicationDependency` edges from trace data: frontend spans carry `applicationId`, `viewName`; backend spans carry `serviceId`, `serverAPIId` — the Trace Assembler persists these as ApplicationDependency records in the Catalog Store (app-level when view is absent, view-level when present). Outputs: E2E traces → Trace Store, ApplicationDependency edges → Catalog Store.
- **Replay Assembler.** Parallel track. Handles two structurally different replay formats: **web** (DOM mutation streams — rrweb JSON or vendor-proprietary) and **mobile** (screenshot sequences or view hierarchy snapshots). Separate reconstruction pipelines — web replay rebuilds a virtual DOM, mobile replay composites screenshots with touch event overlays. Applies server-side privacy re-processing. Synchronizes replay timeline with events, logs, and traces. Outputs: synchronized replays → Replay Store.

**4. Storage Layer.** Two logically separate stores:

- **Catalog Store.** Stores the 7 catalog entities (§6.3) plus `ApplicationDependency` edges. Catalog entities: Application, AppVersion, Module, ModuleVersion, View, UserAction, ErrorGroup. ApplicationDependency connects Application (optionally View) to backend Service (optionally ServerAPI). Aggregation dimensions for metrics and topology nodes for RCA. Low cardinality (thousands to tens of thousands). Relational or graph storage. Populated from two sources: Event Processor discovers entity instances (View, UserAction, ErrorGroup), Trace Assembler discovers ApplicationDependency edges.
- **Telemetry Store.** Five substores — Events, Metrics, Traces, Logs, Replays. Events and Metrics are derived from logs by the Log Processor → Event Processor → Metric Extractor chain; Logs store retains the original plain log records. High volume (millions of events/day at target scale of 200k simultaneous sessions). Column-oriented or time-series databases (ClickHouse, VictoriaMetrics, Elasticsearch).

**5. APM Layer (external).** The existing backend observability system. RUM correlates with APM through two mechanisms: (a) `ApplicationDependency` edges in the Catalog Store connect Application (optionally View) to backend Service (optionally ServerAPI) — persisted, discovered by Trace Assembler; (b) Trace Assembler joins frontend and backend spans via shared `traceId`, connecting user actions to backend services. BusinessTransaction DAG can include `FrontendOperation` nodes (referencing Application, View, UserAction) interleaved with `ServiceOperation` nodes — both inherit from abstract `Operation`. This enables the RCA causal chain to traverse from frontend symptom to backend root cause.

**6. Analysis & RCA.** Consumes data from both Storage and APM layers to support the 6 business goals (§1):

- **Dimensional Analysis.** When an anomaly is detected (error spike, latency regression), automatically scans all tag dimensions (browser, OS, region, app version, device type, module) to identify which values are statistically over-represented. Narrows the investigation scope before full causal chain traversal. Splunk calls this Tag Spotlight, DataDog does it via Watchdog RUM (§2).
- **Version Comparison.** Compares error rates, crash-free rates, and performance metrics across AppVersions and ModuleVersions. Detects regressions introduced by specific releases. Uses ErrorGroup's `firstSeenIn` link to identify new errors per version (§4.6).
- **Impact Quantification.** Counts affected sessions, affected users, and maps impact to specific Views and Modules. Enables business-priority-based triage: an error affecting 40% of checkout sessions is more urgent than one on a help page (§4.2, §4.7).
- **Causal Chain.** Follows the persisted dependency chain from the frontend symptom (slow page, error, frustration signal) through the APM service topology to the backend root cause. Uses ApplicationDependency (Application/View → Service/ServerAPI) to cross from RUM to Service layer, then traverses the backend ServiceDependency graph. This is the primary entry point for the RCA system — RUM provides the symptom, APM topology provides the causal path.

## 8. Business Requirements Coverage Summary

The table below maps each business goal (§1) to the end-to-end pipeline: what is captured on the client, how it is processed on the backend, and which catalog/telemetry entities store the result.

| Business Goal | What Is Captured (Client) | How Is Processed (Backend) | What Is Stored (Data Model) |
|--------------|--------------------------|---------------------------|----------------------------|
| **§1.1 Protect revenue from silent failures** | Events: JS exceptions, HTTP errors, dead clicks, ANR. Traces: XHR/fetch spans with trace context headers. | Errors grouped into ErrorGroups by stack trace fingerprint. Frontend spans joined with backend spans into E2E traces to locate the failing component. | **ErrorGroup** (catalog) — deduplicated error with occurrence count. **Session** (telemetry) — affected session count. **Application → Service** correlation via trace ID. |
| **§1.2 Reduce customer churn** | Events: view loads with Web Vitals (LCP, INP, CLS), frustration signals (rage clicks, dead clicks, thrashed cursor). Device/browser/OS context attributes. | Metrics extracted from events: p95 LCP, frustration score per session. Segmented by device, browser, geo, version via dimensional analysis (Tag Spotlight). | **View** (catalog) — performance aggregated per route. **UserAction** (catalog) — per-action-type duration/error rate. **FrustrationSignal**, **Web Vitals**, **Device/Browser/OS** (telemetry attributes). |
| **§1.3 Increase conversion** | Events: user actions in funnel sequences, feature flag evaluations (flag name + variant recorded on all subsequent events). Session replays per variant. | Funnel analysis: drop-off rates per step. A/B experiment results correlated with error rates and performance per flag variant. | **UserAction** (catalog) — funnel step tracking. **View** (catalog) — funnel page. **FeatureFlagEvaluation** (telemetry attribute) — variant correlation. **SessionReplay** (telemetry) — behavioral evidence. |
| **§1.4 Reduce cost of bad deployments** | Events: errors and performance measurements tagged with `appVersion` and `moduleVersion` set in SDK config. | Version comparison: error rates, crash-free session rates, performance regression per version. New errors first-seen-in-version detection. Module-level isolation. | **AppVersion**, **ModuleVersion** (catalog) — version-scoped aggregation. **ErrorGroup** (catalog) — `firstSeenIn` links to AppVersion. **Module** (catalog) — module-level scoping. |
| **§1.5 Prioritize by business impact** | Events: all telemetry carries `sessionId` and `viewIdentity`. Session lifecycle events (start, end, crash). | Impact quantification: count of affected sessions, affected users, crash-free rate. Per-view and per-module breakdown of error/performance impact. | **Session** (telemetry) — affected session count. **View**, **Module** (catalog) — aggregation dimensions for "where is the impact." **ErrorGroup** (catalog) — affected user count. |
| **§1.6 Reduce recovery time** | Session replays (DOM mutations). Logs (console output, breadcrumbs). Traces with frontend-to-backend span linking. | Replay assembly with synchronized timeline: console logs, network waterfall, error markers overlaid on DOM replay. Trace assembly links frontend symptom to backend root cause. | **SessionReplay** (telemetry) — visual reproduction. **Breadcrumb** (telemetry) — pre-error context. **Application → Service**, **User Action → Backend Trace** correlations — causal chain from click to failing service. |

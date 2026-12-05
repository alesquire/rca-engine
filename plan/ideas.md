File contains ideas to be considered later

* Endpoint clustering trough LLM. in some cases - APIs are clustered by request body that contain customer type etc. It could be not sufficient to cluster APIs only trough BTs
* Use USE metrics as well for Correlation
* Dependency not from service to ServerAPI, but from ServerAPI to ServerAPI
* Two level Story grouping - first level Service to Service, second ServerAPI to ServerAPI. Second has bigger correlation koeff.
* Additional investigation if needed. 
  * read all metrics and try to detect real root cause if this service looks to be a victim/cause
  * read logs and try to understand reason
* use RunBooks as algorithm sources. use LLM for runbook analysis
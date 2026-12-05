### Step Input
* [requirements.md](../docs/requirements.md#scope-1-test_app-application) - business transactions and fault scenarios

### Step description
As a result of step we should emulate user activity and generate faults in the system. As a control point we will use Grafana Dashboard to visualize metrics.  

### Substeps
#### Load Generator
Load generator should automatically emulate user activity. It should emulate users performing business transactions with different workload. For example:
* Search system by name
* Load tenant
* Search system by URL
Load is applied to real test_app test instance, and we capture metric values on real test_app.

It should be possible to:
1. Turn generator on and off
2. Specify workload in terms of RPS
`Insomnia` is a good implementation option. 

#### Fault Generator
We should emulate set of fault scenarios described in [requirements.md](../docs/requirements.md#fault-scenarios). 
emulator should be able to apply and remove fault scenarios. 
Consider Chaos platform usage for this emulation, but some scenarios could require other approach. 
As a result I expect a table that will contain all fault scenarios and description- how to emulate scenario and how to recover from fault. 
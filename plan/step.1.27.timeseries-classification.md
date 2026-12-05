### Step input
* [timeseries](../data/timeseries) - folder with the source pre-classified timeseries. Every file is a dedicated timeseries in CSV format with time in unix format and value columns. File name should be ignored-it can be random. 
* 
### Step Description
Ws should build a solution that performs a timeseries classification. As an input I have prepared a group of timeseries that technically is a `request per second` metric measured over REST methods. Important feature of such metric is that value is non-negative. 
I need to design and implement a solution that will take similar timeseries and perform a categorization. Goal if such categorization is further anomaly detection approach. Depending on category I can use one of category-specific approach, or in some case I cen even say that value prediction and anomaly detection is absolutely impossible. 
I have defined the following categories:
* [smooth](../data/timeseries/rate/smooth) - timeseries with smooth seasonal values. Standard deviation is relatively small. I can easily detect anomalies
* [noizy](../data/timeseries/rate/noizy) - in these timeseries we could also see some seasonality, but there are a lot of noize. 
* [rare](../data/timeseries/rate/rare) - there are a lot of gaps in timeseries, values are irregular, but the origin is zero (values deviates from zero). 
* [flat-rate](../data/timeseries/rate/flat-rate) - in these metrics there is also no seasonality, and standard deviation is usually small. but mathematical expectation is above zero. Usual value is X, seldom value deviates up and down from X. 
* [stairs](../data/timeseries/rate/stairs) - differs from a previous category in mathematical expectation, which value as a baseline can significantly instantly change and after that will stay constant for a time. 

In addition to the categorization I need to calculate `quality` value, that will show how robust prediction can I achieve and how easy is it to detect anomalous value in this timeseries. Possible values:
* strict mathematical sinus will have quality=1. I can predict next value with 100% consistency and I can easily detect if actual value differ from prediction
* white noise with an infinite band. quality =0 as I can't say anything about the next value and there is no prediction. 
Quality will be relatively high for [smooth](../data/timeseries/rate/smooth) type timeseries and will be lower for [rare](../data/timeseries/rate/rare)

I expect that such category separation is not a 100% classification. It could be possible that timeseries will have symptoms pf several category at a time, so the result for every timeseries should be:
* `category factor` - probability from 0 to 1 that timeseries belong to category. this attribute name should be `{category_name}_factor`
* `category` - name of category with the maximal category factor
* `quality` - value from 0 to 1 that shows how robust prediction I can achieve. 

The following should be performed:
1. analyze the provided timeseries and their categorization I made manually
2. propose mathematical methods how this categorization should be achieved. Do a research-which methods are in use. May be- frequency (Fourier) analysis is useful here. prepare an article [categorization.md](../docs/analysis/anomaly-detection/categorization.md) and explain principles and attributes - how timeseries are categorized and how quality should be calculated
3. check that my classification is correct, may be you see more categories here, or may be some categories should be merged instead
4. implement a notebook and class in folder [notebooks](../code/anomaly-detection/notebooks/), that will perform a pre-train operation. all logic should be in class. notebook should only explain the and visualize the result. It should take provided timeseries and evaluate some parameters that will later be used for classification. result of pre-training should be stored to `pretrain.yaml`
5. implement a notebook and class that will take a folder with an arbitrary timeseries and do a categorization. It should be a `categorization.csv` file that will have the following columns:
* file_name
* category factor for each category
* category
* quality

### Substeps

#### Substep 1. Rate metric
Implement logic described above

#### Substep 2. Latency metric
Now we need to make out algorithm polymorphic-it should be able to work with a different nature of metric. The new type of metric is Latency. Latency shows percentile of the duration, how particular methods were executed during this time period (usually 1 minute). This duration depends on various parameters like CPU saturation, logic complexity, cache state etc. But there is some minimal duration - the fastest time the method executes, but the maximal duration could vary a lot. So in value deviation we will see that variation towards zero will be small, while variations of upper bound are comparably big.

What should be done. 
1. I have provided the new dataset [latency](../data/timeseries/latency) that contains only latency values. There is NO manual classification. You should explore this dataset and decide which important categories exist in it. Note that criteria is category predictability. We are building the anomaly detection solution. I need to understand- if I look at a particular value on a particular timeseries- is it easy to classify this value as anomaly or not. Prepare a dedicated document with this analysis and explanation of how these categories should be classified
2. propose a plan-how to introduce new metric type calculation to our previously prepared rate-related logic. I expect that pretrain logic should be different and metric-dependent (while some methods could be reusable), every metric will have its pretrain.yaml. lite pretrain-rate.yaml. But categorization logic should be common. But in anyway-when I pass a timeseries for the analysis, I ALWAYS pass metric type, so it is explicitly known
3. update categorization.md to contain latency-related logic but keep the document compact. If methods will be few in common-it is better to have a dedicated doc than a common one. 

# BioProSense Platform

BioProSense is a bioprocess data analytics engine for biopharmaceutical manufacturing. It ingests real-time sensor data (OPC-UA, Kafka), lab results (LIMS), and batch records to provide:

- Statistical Process Control (SPC) with Western Electric rule violation detection
- Predictive ML models for titer, viability, impurity, and downstream yield
- Batch comparison and golden batch identification
- Multivariate analysis (PCA) and correlation analysis
- GMP-compliant audit trails (21 CFR Part 11)
- Model monitoring, drift detection, and promotion workflows via MLflow

The platform targets biopharmaceutical manufacturing sites running cell culture processes in 2000L+ bioreactors. Key process parameters include pH, dissolved oxygen, temperature, glucose, lactate, and viable cell density (VCD).

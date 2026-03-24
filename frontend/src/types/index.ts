export type { Batch, ProcessDataPoint, BatchDetailResponse, ParameterStats, QualityStatus } from './batch';
export type {
  SyntheticBatchConfig,
  BulkGenerationRequest,
  BatchGenerationResponse,
  BulkGenerationResponse,
  ScenarioInfo,
  StreamStartRequest,
  StreamStatusResponse,
} from './synthetic';

/** Standard API envelope matching backend ApiResponse schema. */
export interface ApiResponse<T = unknown> {
  success: boolean;
  data?: T;
  error?: string;
  error_type?: string;
  meta?: PaginationMeta;
}

export interface PaginationMeta {
  total: number;
  page: number;
  limit: number;
}

/** Auth types */
export interface LoginRequest {
  username: string;
  password: string;
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export interface UserInfo {
  username: string;
  roles: string[];
  email?: string;
  full_name?: string;
}

/** Prediction types */
export interface TiterPredictionRequest {
  batch_id: string;
  prediction_day: number;
}

export interface TiterPredictionResponse {
  predicted_titer_g_l: number;
  confidence_interval_90: [number, number];
  model_version: string;
  feature_importances?: Record<string, number>;
}

export interface ViabilityForecastResponse {
  batch_id: string;
  forecast_days: number[];
  predicted_viability_pct: number[];
  lower_bound: number[];
  upper_bound: number[];
  model_version: string;
}

export interface ImpurityClassificationResponse {
  batch_id: string;
  risk_class: string;
  probability: number;
  hcp_predicted_ppm: number;
  aggregates_predicted_pct: number;
  model_version: string;
}

export interface DownstreamYieldResponse {
  batch_id: string;
  predicted_yield_pct: number;
  confidence_interval_90: [number, number];
  bottleneck_step: string;
  model_version: string;
}

/** Report types */
export type ReportStatus = 'pending' | 'generating' | 'completed' | 'signed' | 'failed';
export type ReportType = 'batch' | 'weekly_trend' | 'monthly_dashboard';

export interface ReportSummary {
  id: string;
  report_type: ReportType;
  batch_id: string | null;
  title: string;
  status: ReportStatus;
  file_checksum: string;
  generated_by: string | null;
  generated_at: string;
}

export interface SignatureInfo {
  id: string;
  user_id: string;
  full_name: string;
  role: string;
  meaning: string;
  ip_address: string;
  signed_at: string;
}

export interface ReportDetail extends ReportSummary {
  file_path: string;
  signatures: SignatureInfo[];
}

export interface BatchComparisonResponse {
  batch_id: string;
  reference_batches: string[];
  aligned_timeseries: Record<string, unknown>;
  deviation_scores: Record<string, number>;
  alignment_method: string;
}


/** Training types */
export type TrainingJobStatus = 'pending' | 'running' | 'completed' | 'failed';
export type ModelType = 'titer' | 'impurity' | 'viability' | 'downstream_yield';
export type DataSource = 'synthetic' | 'real' | 'scenario_aware';

export interface TrainingJob {
  job_id: string;
  model_type: ModelType;
  status: TrainingJobStatus;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  result: Record<string, unknown> | null;
  error: string | null;
  config: Record<string, unknown>;
}

export interface ModelInfo {
  model_type: ModelType;
  name: string;
  algorithm: string;
  metric: string;
  threshold: number;
  description: string;
}

export interface TrainModelRequest {
  model_type: ModelType;
  data_source?: DataSource;
  batch_ids?: string[];
  scenarios?: string[];
  model_name?: string;
  n_trials?: number;
  test_size?: number;
  register_model?: boolean;
}

export interface TrainingBatchInfo {
  batch_id: string;
  product: string;
  is_synthetic: boolean;
  scenario: string;
  start_date: string | null;
}

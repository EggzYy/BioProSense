/** Synthetic data generation TypeScript interfaces matching backend schemas. */

export interface SyntheticBatchConfig {
  product: string;
  facility: string;
  scale_liters: number;
  duration_days: number;
  sampling_frequency_hz: number;
  scenario: string;
  seed?: number;
  quality_outcome?: 'high' | 'normal' | 'low';
  include_lims_data: boolean;
}

export interface BulkGenerationRequest {
  config: SyntheticBatchConfig;
  count: number;
}

export interface BatchGenerationResponse {
  batch_id: string;
  seed_used: number;
  generation_time_seconds: number;
  record_count: number;
  scenario: string;
}

export interface BulkGenerationResponse {
  batches: BatchGenerationResponse[];
  total_generation_time_seconds: number;
}

export interface ScenarioInfo {
  name: string;
  description: string;
  typical_use_case: string;
  quality_impact: string;
}

export interface StreamStartRequest {
  config: SyntheticBatchConfig;
  batch_id: string;
}

export interface StreamStatusResponse {
  batch_id: string;
  is_active: boolean;
  current_day: number;
  data_points_sent: number;
}

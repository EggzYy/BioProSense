/** Batch and process data TypeScript interfaces matching backend schemas. */

export type QualityStatus = 'pending' | 'released' | 'rejected' | 'under_review' | 'completed';

export interface Batch {
  batch_id: string;
  product: string;
  facility: string;
  bioreactor_id: string;
  scale_liters: number;
  start_date: string;
  end_date: string | null;
  final_titer_g_l: number | null;
  final_viability_pct: number | null;
  quality_status: QualityStatus;
  created_at: string;
  is_synthetic?: boolean;
  generation_scenario?: string;
}

export interface ProcessDataPoint {
  time: string;
  batch_id: string;
  parameter_name: string;
  parameter_value: number;
  unit: string;
}

export interface BatchDetailResponse {
  batch_id: string;
  product: string;
  facility: string;
  bioreactor_id: string;
  scale_liters: number;
  start_date: string;
  end_date: string | null;
  final_titer_g_l: number | null;
  final_viability_pct: number | null;
  quality_status: QualityStatus;
  parameter_stats: Record<string, ParameterStats>;
  is_synthetic?: boolean;
  generation_scenario?: string;
}

export interface ParameterStats {
  mean: number;
  std: number;
  min: number;
  max: number;
}

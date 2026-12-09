import type {
  Area,
  Amenity,
  Listing,
  ListingCreateRequest,
  ListingModerationRecord,
  ListingUpdateRequest,
} from "./types/listing";

export interface RegisterRequest {
  full_name: string;
  phone_no: string;
  email: string;
  password: string;
  role: "tenant" | "landlord";
  business_name?: string;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface UserProfile {
  user_id: number;
  full_name: string;
  email: string;
  business_name: string | null;
  created_at: string;
  roles: string[];
}

export type ReadyToMoveParticipationStatus = "active" | "paused" | "inactive";

export interface TenantRentalProfile {
  profile_id: number;
  minimum_budget: string | number | null;
  maximum_budget: string | number | null;
  preferred_room_type: ListingCreateRequest["room_type"] | null;
  expected_move_in_date: string | null;
  expected_duration_months: number | null;
  preferred_locations: Area[];
  required_amenities: string[];
  participation_status: ReadyToMoveParticipationStatus;
  consent_version: string | null;
  consented_at: string | null;
  completeness: {
    percentage: number;
    is_complete: boolean;
    missing_fields: Array<
      "preferred_locations" | "maximum_budget" | "expected_move_in_date"
    >;
  };
  created_at: string;
  updated_at: string;
}

export interface TenantRentalProfileUpdate {
  minimum_budget: number | null;
  maximum_budget: number | null;
  preferred_room_type: ListingCreateRequest["room_type"] | null;
  expected_move_in_date: string | null;
  expected_duration_months: number | null;
  preferred_area_ids: number[];
  required_amenities: string[];
}

export interface ReadyToMoveStatus {
  participation_status: ReadyToMoveParticipationStatus;
  consent_version: string | null;
  consented_at: string | null;
  current_consent_version: string;
  consent_is_current: boolean;
}

export interface UserProfileUpdate {
  full_name?: string;
  business_name?: string | null;
}

export type ReportTarget = "listing" | "landlord" | "user" | "lead";
export type ReportReason =
  | "scam"
  | "fake_listing"
  | "inaccurate_info"
  | "abusive"
  | "misleading_price"
  | "incorrect_availability"
  | "unauthorized_property"
  | "harassment"
  | "fake_account"
  | "suspicious_payment_request"
  | "policy_violation"
  | "other";
export type ReportStatus =
  | "open"
  | "under_review"
  | "resolved"
  | "dismissed";

export interface ReportCreateRequest {
  target: ReportTarget;
  listing_id?: number;
  target_user_id?: number;
  lead_id?: number;
  reason: ReportReason;
  details: string;
}

export interface ReportResolutionRequest {
  note: string;
}

export type ReportPriority = "low" | "normal" | "high" | "urgent";

export interface AccountModerationResult {
  user_id: number;
  is_suspended: boolean;
  action: "restricted" | "restored";
  reason: string;
  actor_user_id: number;
  created_at: string;
}

export type AdminPermission =
  | "operations.read"
  | "accounts.read"
  | "accounts.restrict"
  | "accounts.roles"
  | "listings.review"
  | "vacancies.read"
  | "vacancies.manage"
  | "reports.read"
  | "reports.manage"
  | "reports.resolve"
  | "disputes.read"
  | "disputes.resolve"
  | "verification.review"
  | "verification.evidence.read"
  | "notifications.read"
  | "permissions.manage"
  | "audit.read"
  | "abuse.read"
  | "abuse.manage"
  | "support.read"
  | "support.manage";

export interface AdminAuditEvent {
  event_id: number;
  actor_user_id: number | null;
  actor_role: string;
  action_type: string;
  resource_type: string;
  resource_id: string | null;
  created_at: string;
  outcome: "success" | "denied" | "failed";
  reason: string | null;
  request_id: string | null;
}

export interface AdminOperationsOverview {
  as_of: string;
  registered_tenants: number;
  registered_landlords: number;
  active_accounts: number;
  restricted_accounts: number;
  open_vacancies: number;
  open_vacancies_past_expiration: number;
  upcoming_vacancies_past_availability_date: number;
  moderated_listings: number;
  pending_verifications: number;
  outstanding_reports: number;
  open_disputes: number;
  open_support_cases: number;
  open_abuse_indicators: number;
  subscriptions: { available: boolean; message: string | null };
  payments: { available: boolean; message: string | null };
  support: { available: boolean; message: string | null };
  recent_activity: Array<{
    event_type:
      | "account_moderation"
      | "listing_moderation"
      | "report"
      | "lead_dispute"
      | "verification"
      | "vacancy"
      | "admin_permission"
      | "role_assignment"
      | "support_case"
      | "abuse_indicator";
    target_id: number;
    action: string;
    actor_user_id: number | null;
    created_at: string;
  }>;
}

export type AnalyticsGrain = "daily" | "weekly" | "monthly";

export interface MarketplaceAnalyticsBucket {
  bucket_start: string;
  tenant_registrations: number;
  landlord_registrations: number;
  vacancies_opened: number;
  vacancies_filled: number;
  enquiries: number;
  completed_viewings: number;
  match_exposures: number;
  match_conversions: number;
}

export interface MarketplaceAnalytics {
  reporting_period: {
    start_date: string;
    end_date: string;
    start_at: string;
    end_at_exclusive: string;
    grain: AnalyticsGrain;
  };
  inventory: {
    as_of: string;
    registered_tenants: number;
    registered_landlords: number;
    total_rooms: number;
    total_properties: number | null;
    property_count_available: boolean;
    property_count_note: string;
    active_vacancies: number;
    upcoming_vacancies: number;
    filled_vacancies: number;
    cancelled_vacancies: number;
    expired_vacancies: number;
    total_enquiries: number;
    active_enquiries: number;
  };
  metrics: {
    vacancies_opened: number;
    vacancies_filled: number;
    vacancy_fill_rate_numerator: number;
    vacancy_fill_rate_denominator: number;
    enquiries: number;
    completed_viewings: number;
    average_time_to_fill_days: number | null;
    average_landlord_response_hours: number | null;
    vacancy_fill_rate: number | null;
    vacancy_enquiry_conversion_rate: number | null;
    tenant_to_vacancy_match_conversion_rate: number | null;
  };
  data_quality: {
    fills_without_prior_open_event: number;
    filled_events_without_occupancy: number;
    enquiries_without_lead_history: number;
    enquiries_without_landlord_response_record: number;
  };
  buckets: MarketplaceAnalyticsBucket[];
  metric_definitions: Record<string, string>;
}

export interface TenantJourneyConversion {
  numerator: number | null;
  denominator: number | null;
  rate: number | null;
  available: boolean;
  measurement: "event_cohort" | "current_snapshot" | "unavailable";
  definition: string;
  limitation: string | null;
}

export interface TenantJourneyAnalytics {
  reporting_period: {
    start_date: string;
    end_date: string;
    start_at: string;
    end_at_exclusive: string;
    grain: AnalyticsGrain;
    as_of: string;
  };
  counts: {
    tenant_registrations: number;
    rental_profiles_created: number;
    currently_complete_profiles: number;
    ready_to_move_activations: number;
    discovered_vacancies: number;
    vacancy_detail_views: number | null;
    saved_listing_records: number;
    saved_vacancy_events: number | null;
    enquiries: number;
    viewings_arranged: number;
    successful_rental_outcomes: number;
  };
  metrics: {
    profile_completion: TenantJourneyConversion;
    ready_to_move_activation: TenantJourneyConversion;
    vacancy_detail_to_enquiry: TenantJourneyConversion;
    saved_vacancy_to_enquiry: TenantJourneyConversion;
    enquiry_to_viewing: TenantJourneyConversion;
    viewing_to_successful_outcome: TenantJourneyConversion;
    tenant_time_to_find_accommodation_days: number | null;
    tenant_time_to_find_available: boolean;
    tenant_time_to_find_limitation: string;
  };
  event_coverage: Array<{
    event: string;
    available: boolean;
    source: string;
    limitation: string;
  }>;
  data_quality: {
    enquiries_without_lead_stage_history: number;
    viewing_events_without_vacancy_link: number;
    saved_listing_history_is_complete: boolean;
    profile_completion_event_available: boolean;
    ready_to_move_activation_history_is_complete: boolean;
  };
}

export interface AnalyticsConversion {
  numerator: number | null;
  denominator: number | null;
  rate: number | null;
  available: boolean;
  definition: string;
  limitation: string | null;
}

export interface MatchingNotificationAnalytics {
  reporting_period: {
    start_date: string;
    end_date: string;
    start_at: string;
    end_at_exclusive: string;
    grain: AnalyticsGrain;
    as_of: string;
  };
  matching: {
    total_matches_generated: number;
    matches_by_score_range: Array<{
      label: string;
      minimum_inclusive: number;
      maximum_exclusive: number | null;
      matches: number;
    }>;
    average_compatibility_score: number | null;
    eligible_tenant_candidates: number;
    eligible_vacancy_candidates: number;
    matching_executions: number;
    average_execution_time_ms: number | null;
    currently_stale_matches: number;
    match_to_enquiry: AnalyticsConversion;
    match_to_viewing: AnalyticsConversion;
    match_to_successful_rental: AnalyticsConversion;
    historical_run_metrics_available: boolean;
    historical_run_metrics_limitation: string;
  };
  notifications: {
    notifications_generated: number;
    notifications_processed: number;
    retry_rate: number | null;
    provider_confirmed_whatsapp_deliveries: number;
    provider_confirmed_whatsapp_delivery_rate: number | null;
    notification_to_vacancy_view: AnalyticsConversion;
    notification_to_enquiry: AnalyticsConversion;
    duplicate_prevention_enforced: boolean;
    duplicate_prevention_mechanism: string;
    duplicate_suppressions_observed: number | null;
    duplicate_suppression_count_available: boolean;
    channels: Array<{
      channel: "in_app" | "whatsapp";
      attempts: number;
      notifications_attempted: number;
      succeeded: number;
      failed: number;
      pending: number;
      retrying_notifications: number;
      retry_rate: number | null;
      accepted_rate: number | null;
      failed_rate: number | null;
      provider_confirmed_deliveries: number | null;
      provider_confirmed_delivery_rate: number | null;
      provider_read_receipts: number | null;
      average_processing_latency_seconds: number | null;
      average_provider_delivery_latency_seconds: number | null;
    }>;
  };
  event_coverage: Array<{
    event: string;
    available: boolean;
    source: string;
    limitation: string;
  }>;
}

export type SupportCaseCategory =
  | "account_assistance"
  | "listing_assistance"
  | "verification_problem"
  | "payment_subscription_dispute"
  | "technical_support"
  | "other";
export type SupportCaseStatus =
  | "open"
  | "in_progress"
  | "waiting_on_user"
  | "resolved"
  | "closed";
export type SupportCasePriority = "low" | "normal" | "high" | "urgent";

export interface SupportCaseRecord {
  case_id: number;
  requester_user_id: number;
  category: SupportCaseCategory;
  subject: string;
  details: string;
  status: SupportCaseStatus;
  priority: SupportCasePriority;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
  closed_at: string | null;
  resolution_note: string | null;
}

export interface AdminSupportCaseRecord extends SupportCaseRecord {
  assigned_admin_user_id: number | null;
  assigned_at: string | null;
}

export interface SupportCaseHistoryRecord {
  history_id: number;
  case_id: number;
  actor_user_id: number;
  action:
    | "created"
    | "assigned"
    | "status_changed"
    | "priority_changed"
    | "note_added";
  note: string | null;
  created_at: string;
}

export interface AbuseIndicatorHistoryRecord {
  history_id: number;
  indicator_id: number;
  actor_user_id: number;
  action: "assigned" | "status_changed" | "note_added";
  note: string | null;
  created_at: string;
}

export type AbuseSignalType =
  | "repeated_reports"
  | "listing_activity"
  | "failed_authentication"
  | "frequent_enquiries"
  | "duplicate_enquiries"
  | "contact_sharing_attempts"
  | "unusual_admin_activity";
export type AbuseIndicatorStatus =
  | "open"
  | "investigating"
  | "false_positive"
  | "confirmed"
  | "resolved";
export type AbuseIndicatorReviewStatus = Exclude<
  AbuseIndicatorStatus,
  "open"
>;

export interface AbuseIndicatorRecord {
  indicator_id: number;
  signal_type: AbuseSignalType;
  subject_type: string;
  subject_id: string;
  related_resource_type: string | null;
  related_resource_id: string | null;
  observation_count: number;
  threshold: number;
  window_minutes: number;
  window_start: string;
  priority: "normal" | "high" | "urgent";
  status: AbuseIndicatorStatus;
  assigned_admin_user_id: number | null;
  resolution_note: string | null;
  resolved_by_user_id: number | null;
  resolved_at: string | null;
  first_detected_at: string;
  last_detected_at: string;
  created_at: string;
  updated_at: string;
}

export interface AdminUserRecord {
  user_id: number;
  full_name: string;
  roles: string[];
  is_suspended: boolean;
  created_at: string;
}

export interface AdminVacancyRecord {
  vacancy_id: number;
  listing_id: number;
  listing_title: string;
  listing_address: string;
  landlord_user_id: number;
  landlord_name: string;
  availability_date: string;
  monthly_rent: number | string;
  status: Vacancy["status"];
  expires_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface AdminPermissionHistoryRecord {
  history_id: number;
  target_user_id: number;
  actor_user_id: number | null;
  actor_type: "user" | "system";
  permission: AdminPermission;
  action: "granted" | "revoked";
  reason: string;
  created_at: string;
}

export interface AdminRoleAssignmentHistoryRecord {
  history_id: number;
  target_user_id: number;
  actor_user_id: number;
  role_name: "landlord";
  action: "granted";
  reason: string;
  created_at: string;
}

export interface AccountModerationHistoryRecord {
  history_id: number;
  target_user_id: number;
  actor_user_id: number;
  action: "restricted" | "restored";
  reason: string;
  created_at: string;
}

export type TrustVerificationType =
  | "tenant_identity"
  | "landlord_identity"
  | "property_authorization";
export type TrustVerificationStatus =
  | "not_started"
  | "pending"
  | "needs_information"
  | "approved"
  | "rejected"
  | "expired";
export type PublicTrustStatus =
  | "verified"
  | "under_review"
  | "rejected"
  | "expired"
  | "unverified";

export interface TrustVerificationRequest {
  request_id: number;
  verification_type: TrustVerificationType;
  listing_id: number | null;
  status: TrustVerificationStatus;
  decision_reason: string | null;
  expires_at: string | null;
  reviewed_at: string | null;
  submitted_at: string;
  updated_at: string;
}

export interface AdminTrustVerificationRequest extends TrustVerificationRequest {
  user_id: number;
  evidence_statement: string;
  reviewer_user_id: number | null;
}

export interface TrustVerificationEvidence {
  evidence_id: number;
  content_type: "application/pdf" | "image/jpeg" | "image/png";
  file_size_bytes: number;
  uploaded_at: string;
}

export interface AccountPhoneVerificationStatus {
  verified: boolean;
  status: TrustVerificationStatus;
  submitted_at: string | null;
  reviewed_at: string | null;
  expires_at: string | null;
  verification_disclaimer: string;
}

export interface TrustVerificationSubmission {
  verification_type: TrustVerificationType;
  listing_id?: number;
  evidence_statement: string;
}

export interface TrustVerificationHistoryRecord {
  history_id: number;
  request_id: number;
  action:
    | "submitted"
    | "resubmitted"
    | "approved"
    | "rejected"
    | "information_requested"
    | "expired"
    | "evidence_accessed"
    | "evidence_purged";
  actor_type: "user" | "system";
  actor_user_id: number | null;
  note: string | null;
  created_at: string;
}

export interface PublicListingTrustIndicators {
  phone_verified: boolean;
  phone_status: PublicTrustStatus;
  phone_confirmed_at: string | null;
  identity_status: PublicTrustStatus;
  property_authorization_status: PublicTrustStatus;
  identity_confirmed_at: string | null;
  property_authorization_confirmed_at: string | null;
  listing_moderation_status: "approved" | "rejected" | "flagged" | null;
  listing_moderated_at: string | null;
  listing_updated_at: string;
  verification_disclaimer: string;
}

export interface ListingTrustSummary extends PublicListingTrustIndicators {
  active_listing_count: number;
  account_created_at: string;
}

export interface TenantTrustIndicators {
  phone_status: PublicTrustStatus;
  phone_confirmed_at: string | null;
  identity_status: PublicTrustStatus;
  identity_confirmed_at: string | null;
  verification_disclaimer: string;
}

export interface ReportResponse {
  report_id: number;
  listing_id: number | null;
  target_user_id: number | null;
  lead_id: number | null;
  tenant_id: number;
  admin_id: number | null;
  reason: ReportReason;
  status: ReportStatus;
  priority: ReportPriority;
  details: string | null;
  closure_reason: string | null;
  created_at: string;
  assigned_at: string | null;
  escalated_at: string | null;
  closed_at: string | null;
}

export interface ReportHistoryRecord {
  history_id: number;
  report_id: number;
  actor_user_id: number;
  action:
    | "submitted"
    | "assigned"
    | "resolved"
    | "dismissed"
    | "note_added"
    | "priority_changed"
    | "escalated";
  note: string | null;
  created_at: string;
}

export interface ContactRequest {
  request_id: number;
  listing_id: number;
  status: "pending" | "approved" | "rejected" | "cancelled" | "closed";
  requested_at: string;
  vacancy_id?: number | null;
  closure_reason?: string | null;
  closed_at?: string | null;
  listing_title?: string;
  listing_address?: string;
  tenant_name?: string;
  conversation_id?: number | null;
}

export type LeadStage =
  | "NEW"
  | "CONTACTED"
  | "VIEWING_SCHEDULED"
  | "VIEWING_COMPLETED"
  | "INTERESTED"
  | "RENTED"
  | "UNSUCCESSFUL";
export type LeadResolutionStage = LeadStage;
export type LeadHistoryStage = LeadStage | "DISPUTED";
export type LeadDisputeStatus = "none" | "open" | "resolved" | "dismissed";

export interface Lead {
  lead_id: number;
  contact_request_id: number;
  tenant_id: number;
  landlord_id: number;
  listing_id: number;
  stage: LeadStage;
  dispute_status: LeadDisputeStatus;
  rented_at: string | null;
  unsuccessful_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface LeadStageHistory {
  history_id: number;
  from_stage: LeadHistoryStage | null;
  to_stage: LeadHistoryStage;
  actor_user_id: number;
  changed_at: string;
  note: string | null;
}

export interface LeadDetail extends Lead {
  history: LeadStageHistory[];
}

export interface LeadConversionSummary {
  total_leads: number;
  closed_leads: number;
  conversion_rate: number;
  stages: {
    new: number;
    contacted: number;
    viewing_scheduled: number;
    viewing_completed: number;
    interested: number;
    rented: number;
    unsuccessful: number;
    disputed: number;
  };
}

export interface TenantLead extends Omit<
  Lead,
  "tenant_id" | "landlord_id" | "unsuccessful_reason"
> {
  listing_title: string;
  listing_address: string;
}

export interface TenantLeadDetail extends TenantLead {
  history: Array<{
    history_id: number;
    from_stage: LeadHistoryStage | null;
    to_stage: LeadHistoryStage;
    changed_at: string;
  }>;
}

export interface AdminLeadDispute extends Lead {
  tenant_name: string;
  landlord_name: string;
  listing_title: string;
  listing_address: string;
  report_id: number;
  report_status: ReportStatus;
  report_reason: ReportReason;
  report_details: string | null;
  report_created_at: string;
  history: LeadStageHistory[];
  report_history: ReportHistoryRecord[];
  dispute_history: Array<{
    history_id: number;
    lead_id: number;
    report_id: number | null;
    actor_user_id: number;
    action: "opened" | "resolved" | "dismissed";
    reason: string | null;
    created_at: string;
  }>;
}

export type ListingAvailability = "available" | "reserved" | "occupied";

export type VacancyStatus =
  | "upcoming"
  | "open"
  | "paused"
  | "filled"
  | "cancelled"
  | "expired";

export interface Vacancy {
  vacancy_id: number;
  listing_id: number;
  availability_date: string;
  monthly_rent: string | number;
  status: VacancyStatus;
  expires_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface VacancySummary {
  total_vacancies: number;
  upcoming: number;
  open: number;
  paused: number;
  filled: number;
  cancelled: number;
  expired: number;
}

export interface VacancyLifecycleEvent {
  event_id: number;
  vacancy_id: number;
  event_type:
    | "created"
    | "opened"
    | "paused"
    | "resumed"
    | "updated"
    | "filled"
    | "cancelled"
    | "expired";
  previous_status: VacancyStatus | null;
  new_status: VacancyStatus;
  actor_type: "user" | "system";
  actor_user_id: number | null;
  actor_name: string | null;
  occurred_at: string;
  event_metadata: Record<string, unknown> | null;
}

export type VacancyMatchCriterionName =
  | "location"
  | "budget"
  | "accommodation_type"
  | "move_in_date";

export interface VacancyMatchCriterion {
  criterion: VacancyMatchCriterionName;
  points_awarded: string | number;
  maximum_points: number;
  explanation: string;
}

export interface VacancyMatchProfile {
  preferred_locations: string[];
  minimum_budget: string | number | null;
  maximum_budget: string | number;
  preferred_room_type: ListingCreateRequest["room_type"] | null;
  expected_move_in_date: string;
  expected_duration_months: number | null;
  required_amenities: string[];
}

export interface VacancyMatch {
  compatibility_score: string | number;
  profile: VacancyMatchProfile;
  tenant_trust: TenantTrustIndicators | null;
  eligibility_explanations: string[];
  criteria: VacancyMatchCriterion[];
}

export interface VacancyMatchPage {
  items: VacancyMatch[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface TenantVacancyMatch {
  match_exposure_id: number;
  match_review?: string | null;
  vacancy_id: number;
  listing_id: number;
  room_title: string;
  area_name: string;
  monthly_rent: string | number;
  availability_date: string;
  room_type: ListingCreateRequest["room_type"];
  vacancy_status: "open";
  listing_updated_at: string;
  vacancy_updated_at: string;
  landlord_trust: PublicListingTrustIndicators;
  compatibility_score: string | number;
  criteria: VacancyMatchCriterion[];
  eligibility_explanations: string[];
}

export interface TenantVacancyMatchPage {
  items: TenantVacancyMatch[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface VacancyCreateRequest {
  availability_date: string;
  monthly_rent: number;
  expires_at?: string | null;
}

export interface VacancyUpdateRequest {
  availability_date?: string;
  monthly_rent?: number;
  expires_at?: string | null;
}

export interface VacancyCompletionRequest {
  tenant_id: number;
  move_in_date: string;
  lead_id?: number | null;
}

export interface Occupancy {
  occupancy_id: number;
  vacancy_id: number;
  listing_id: number;
  tenant_id: number;
  move_in_date: string;
  move_out_date: string | null;
  monthly_rent: string | number;
  created_at: string;
  updated_at: string;
}

export interface VacancyCompletion {
  vacancy: Vacancy;
  occupancy: Occupancy;
  closed_enquiry_count: number;
  unsuccessful_lead_count: number;
  unlinked_enquiry_count: number;
}

export type LandlordAnalyticsGrain = "daily" | "weekly" | "monthly";

export interface LandlordPerformanceAnalyticsFilters {
  start_date: string;
  end_date: string;
  grain: LandlordAnalyticsGrain;
  listing_id?: number;
  property_listing_id?: number;
}

export interface LandlordPerformanceAnalytics {
  as_of: string;
  reporting_period: {
    start_date: string;
    end_date: string;
    start_at: string;
    end_at_exclusive: string;
    grain: LandlordAnalyticsGrain;
  };
  scope: {
    scope: "landlord" | "listing" | "property";
    listing_id: number | null;
    listing_title: string | null;
    property_address: string | null;
    scope_note: string;
  };
  metrics: {
    current_open_vacancies: number;
    upcoming_vacancies: number;
    filled_vacancies: number;
    enquiries: number;
    relevant_vacancies: number;
    average_enquiries_per_vacancy: number | null;
    completed_viewings: number;
    viewing_conversion_rate: number | null;
    average_time_to_fill_days: number | null;
    average_enquiry_response_hours: number | null;
    active_interested_tenants: number;
    unresolved_enquiries: number;
    delayed_enquiry_responses: number;
  };
  vacancies: Array<{
    vacancy_id: number;
    listing_id: number;
    listing_title: string;
    availability_date: string;
    current_status: string;
    enquiries: number;
    completed_viewings: number;
    viewing_conversion_rate: number | null;
    average_response_hours: number | null;
    time_to_fill_days: number | null;
    insights: string[];
  }>;
  buckets: Array<{
    bucket_start: string;
    vacancies_opened: number;
    vacancies_filled: number;
    enquiries: number;
    completed_viewings: number;
  }>;
  data_quality: {
    enquiries_without_vacancy_link: number;
    enquiries_without_response_history: number;
    fills_without_valid_open_history: number;
    filled_vacancies_without_occupancy: number;
    preference_limitation_available: boolean;
    preference_limitation_note: string;
  };
  metric_definitions: Record<string, string>;
  insight_rules: Record<string, string>;
}

export interface Conversation {
  conversation_id: number;
  contact_request_id: number;
  created_at: string;
  counterpart_name?: string | null;
  accommodation_title?: string | null;
  latest_preview?: string | null;
  latest_activity_at?: string;
  unread?: boolean;
}

export type AssistantRole = "tenant" | "landlord";

export interface AssistantConversation {
  conversation_id: number;
  assistant_role: AssistantRole;
  created_at: string;
  updated_at: string;
  last_message: string | null;
}

export interface AssistantListingResult {
  listing: Listing;
  area_name: string;
}

export interface AssistantNotification {
  kind: "listing_approved" | "listing_rejected";
  listing_id: number;
  listing_title: string;
  reason: string | null;
}

export interface AssistantDraft {
  area_id: number | null;
  area_name: string | null;
  title: string | null;
  description: string | null;
  room_type: string | null;
  monthly_rent: string | null;
  deposit_amount: string | null;
  address: string | null;
  date_available: string | null;
  amenities: string[];
  missing_fields: string[];
  ready_to_confirm: boolean;
}

export interface AssistantMessage {
  message_id: number;
  sender_role: "user" | "assistant";
  content: string;
  created_at: string;
  listings: AssistantListingResult[];
  draft: AssistantDraft | null;
  created_listing: Listing | null;
  notification: AssistantNotification | null;
}

export interface AssistantConversationDetail extends AssistantConversation {
  messages: AssistantMessage[];
}

export type MessageStatus = "sent" | "read";

export interface ConversationMessage {
  message_id: number;
  conversation_id: number;
  sender_id: number;
  content: string;
  status: MessageStatus;
  sent_at: string;
  read_at: string | null;
  whatsapp_delivery_status: "sent" | "failed" | null;
}

export interface WhatsAppStatus {
  enabled: boolean;
}

export type SavedSearchRoomType =
  | "single_room"
  | "shared_room"
  | "bachelor_flat"
  | "self_contained";

export interface SavedSearch {
  saved_search_id: number;
  location: string | null;
  room_type: SavedSearchRoomType | null;
  minimum_rent: string | number | null;
  maximum_rent: string | number | null;
  amenities: string[];
  alerts_enabled: boolean;
  created_at: string;
}

export interface SavedSearchCreateRequest {
  location?: string;
  room_type?: SavedSearchRoomType;
  minimum_rent?: number;
  maximum_rent?: number;
  amenities?: string[];
  alerts_enabled?: boolean;
}

export interface SavedListingStatus {
  listing_id: number;
  saved: boolean;
}

export type RentalInterestRoomType =
  | "single_room"
  | "shared_room"
  | "bachelor_flat"
  | "self_contained";

export type RentalInterestStatus =
  | "active"
  | "waitlisted"
  | "contacted"
  | "invited_to_apply"
  | "converted"
  | "withdrawn"
  | "expired"
  | "closed";

export interface InterestOpportunitySummary {
  opportunity_id: number;
  listing_id: number;
  listing_title: string;
  address: string;
  area_name: string;
  room_type: RentalInterestRoomType;
  monthly_rent: string | number;
  amenities: string[];
  available_from: string;
  available_until: string | null;
  available_units: number | null;
  expected_rental_duration_months: number | null;
}

export interface InterestOpportunity extends InterestOpportunitySummary {
  status: "open" | "closed";
  availability_status: "open" | "full" | "closed";
  max_active_registrations: number;
  active_registration_count: number;
  waitlist_count: number;
  waitlist_enabled: boolean;
}

export interface InterestOpportunityRequest {
  available_from: string;
  available_until?: string | null;
  available_units?: number | null;
  max_active_registrations: number;
  waitlist_enabled: boolean;
  expected_rental_duration_months: number | null;
}

export interface RentalInterestStatusHistory {
  from_status: string | null;
  to_status: RentalInterestStatus;
  changed_at: string;
  note: string | null;
}

export interface RentalInterest {
  interest_id: number;
  opportunity: InterestOpportunitySummary;
  expected_move_in_date: string;
  expected_duration_months: number;
  monthly_budget: string | number;
  preferred_room_type: RentalInterestRoomType | null;
  required_amenities: string[];
  status: RentalInterestStatus;
  reservation_confirmed: false;
  registered_at: string;
  expires_at: string;
  history: RentalInterestStatusHistory[];
}

export interface LandlordRentalInterest extends RentalInterest {
  tenant_name: string;
  compatibility_score: number;
  compatibility_reasons: string[];
}

export interface Notification {
  notification_id: number;
  interest_id: number | null;
  listing_id: number | null;
  vacancy_id: number | null;
  tenant_profile_id: number | null;
  contact_request_id: number | null;
  lead_id: number | null;
  event_type:
    | "interest_registered"
    | "interest_status_updated"
    | "interest_promoted"
    | "interest_expired"
    | "opportunity_closed"
    | "interest_withdrawn"
    | "saved_search_match"
    | "vacancy_match"
    | "vacancy_updated"
    | "enquiry_updated"
    | "viewing_updated";
  title: string;
  body: string;
  created_at: string;
  read_at: string | null;
  digest_count: number;
  digest_items: NotificationDigestRecommendation[];
}

export interface NotificationDigestRecommendation {
  listing_id: number | null;
  vacancy_id: number | null;
}

export interface NotificationHistoryPage {
  items: Notification[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface NotificationUnreadCount {
  unread_count: number;
}

export interface NotificationMarkAllReadResult {
  updated_count: number;
  read_at: string;
}

export type NotificationPreferenceCategory =
  | "vacancy_match"
  | "saved_search"
  | "enquiry_updates"
  | "viewing_updates"
  | "rental_interest_updates";
export type NotificationPreferenceChannel = "in_app" | "whatsapp";

export interface NotificationPreferenceSetting {
  event_category: NotificationPreferenceCategory;
  channel: NotificationPreferenceChannel;
  enabled: boolean;
  consented_at: string | null;
  updated_at: string | null;
  supported: boolean;
  available: boolean;
}

export interface NotificationPreferences {
  settings: NotificationPreferenceSetting[];
  email_supported: boolean;
  frequency_supported: boolean;
  frequency: "immediate" | "daily";
  delivery_schedule: NotificationDeliverySchedule;
}

export interface NotificationDeliverySchedule {
  timezone: string;
  saved_search_frequency: "immediate" | "daily";
  quiet_hours_enabled: boolean;
  quiet_hours_start: string | null;
  quiet_hours_end: string | null;
}

export interface AdminNotificationDeliveryAttempt {
  channel: string;
  attempt_number: number;
  outcome: string;
  provider_reference: string | null;
  provider_status: string | null;
  provider_status_at: string | null;
  error_details: string | null;
  attempted_at: string;
}

export interface AdminNotificationRecord {
  notification_id: number;
  event_type: string;
  notification_type: string;
  status: string;
  in_app_visible: boolean;
  whatsapp_delivery_status: string;
  scheduled_at: string;
  created_at: string;
  sent_at: string | null;
  attempts: number;
  last_error: string | null;
  delivery_attempts: AdminNotificationDeliveryAttempt[];
}

export interface NotificationChannelPerformance {
  channel: string;
  attempts: number;
  succeeded: number;
  failed: number;
  pending: number;
  success_rate: number;
}

export interface NotificationOperationsMetrics {
  due_notifications: number;
  processing_notifications: number;
  failed_notifications: number;
  oldest_due_at: string | null;
  oldest_due_age_seconds: number | null;
  workers: {
    worker_id: string;
    status: string;
    started_at: string;
    heartbeat_at: string;
    stopped_at: string | null;
    processed_events: number;
    notifications_sent: number;
    notifications_failed: number;
    notifications_recovered: number;
    last_error: string | null;
  }[];
  pending_notifications: number;
  successfully_delivered_notifications: number;
  channel_performance: NotificationChannelPerformance[];
  common_failure_reasons: { reason: string; count: number }[];
  pending_outbox_events: number;
  processing_outbox_events: number;
  failed_outbox_events: number;
  stuck_processing_notifications: number;
  failed_delivery_attempts_15m: number;
  delivery_attempts_15m: number;
}

export interface AdminNotificationOutboxEvent {
  outbox_event_id: number;
  event_type: string;
  status: "pending" | "processing" | "processed" | "failed";
  available_at: string;
  created_at: string;
  attempts: number;
  failure_recorded: boolean;
}

export interface RentalInterestCreateRequest {
  expected_move_in_date: string;
  expected_duration_months: number;
  monthly_budget: number;
  preferred_room_type?: RentalInterestRoomType | null;
  required_amenities: string[];
  join_waitlist: boolean;
}

export interface ReceivedRentalInterestFilters {
  opportunity_id?: number;
  move_in_from?: string;
  move_in_until?: string;
  minimum_budget?: number;
  maximum_budget?: number;
  preferred_room_type?: RentalInterestRoomType;
  required_amenities?: string[];
}

export interface Review {
  review_id: number;
  contact_request_id: number;
  rating: number;
  comment: string | null;
  created_at: string;
}

export interface ReviewCreateRequest {
  contact_request_id: number;
  rating: number;
  comment?: string;
}

interface TokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
}

const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/+$/, "");

export class ApiError extends Error {
  constructor(
    message: string,
    readonly statusCode: number,
    readonly code: string | null = null,
    readonly detail: unknown = null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function buildApiUrl(path: string): string {
  return `${apiBaseUrl}${path.startsWith("/") ? path : `/${path}`}`;
}

async function requestJson<T>(
  path: string,
  init: RequestInit = {},
  onHeaders?: (headers: Headers, status: number) => void,
): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body instanceof FormData) {
    headers.delete("Content-Type");
  } else if (init.body !== undefined) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(buildApiUrl(path), {
    ...init,
    headers,
  });
  const contentType = response.headers.get("content-type") ?? "";
  const body: unknown = contentType.includes("application/json")
    ? await response.json()
    : await response.text();

  if (!response.ok) {
    throw new ApiError(
      getErrorMessage(body, response.status),
      response.status,
      getErrorCode(body),
      typeof body === "object" && body !== null && "detail" in body ? body.detail : null,
    );
  }

  onHeaders?.(response.headers, response.status);
  return body as T;
}

function getErrorMessage(body: unknown, statusCode: number): string {
  if (typeof body === "object" && body !== null && "detail" in body) {
    const detail = body.detail;
    if (typeof detail === "string") {
      return detail;
    }
    if (
      typeof detail === "object" &&
      detail !== null &&
      "message" in detail &&
      typeof detail.message === "string"
    ) {
      return detail.message;
    }
    if (Array.isArray(detail)) {
      const messages = detail
        .map((item) => {
          if (
            typeof item === "object" &&
            item !== null &&
            "msg" in item &&
            typeof item.msg === "string"
          ) {
            return item.msg;
          }
          return null;
        })
        .filter((message): message is string => message !== null);
      if (messages.length > 0) {
        return messages.join(" ");
      }
    }
  }

  return `Request failed with status ${statusCode}.`;
}

function getErrorCode(body: unknown): string | null {
  if (
    typeof body !== "object" ||
    body === null ||
    !("detail" in body) ||
    typeof body.detail !== "object" ||
    body.detail === null ||
    !("code" in body.detail) ||
    typeof body.detail.code !== "string"
  ) {
    return null;
  }
  return body.detail.code;
}

export function registerAccount(
  payload: RegisterRequest,
): Promise<UserProfile> {
  return requestJson<UserProfile>("/api/v1/auth/register", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function login(
  payload: LoginRequest,
): Promise<TokenResponse> {
  return requestJson<TokenResponse>("/api/v1/auth/login", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getMyProfile(accessToken: string): Promise<UserProfile> {
  return requestJson<UserProfile>("/api/v1/users/me", {
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
}

export function getMyTenantRentalProfile(accessToken: string): Promise<TenantRentalProfile> {
  return requestJson<TenantRentalProfile>("/api/v1/users/me/rental-profile", {
    headers: { Authorization: `Bearer ${accessToken}` },
  });
}

export function createMyTenantRentalProfile(
  accessToken: string,
): Promise<TenantRentalProfile> {
  return requestJson<TenantRentalProfile>(
    "/api/v1/users/me/rental-profile",
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function updateMyTenantRentalProfile(
  accessToken: string,
  changes: TenantRentalProfileUpdate,
): Promise<TenantRentalProfile> {
  return requestJson<TenantRentalProfile>(
    "/api/v1/users/me/rental-profile",
    {
      method: "PATCH",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify(changes),
    },
  );
}

export function getMyReadyToMoveStatus(
  accessToken: string,
): Promise<ReadyToMoveStatus> {
  return requestJson<ReadyToMoveStatus>("/api/v1/users/me/ready-to-move", {
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
}

export function activateMyReadyToMoveParticipation(
  accessToken: string,
  consentVersion: string,
): Promise<ReadyToMoveStatus> {
  return requestJson<ReadyToMoveStatus>(
    "/api/v1/users/me/ready-to-move/activate",
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({
        consent_accepted: true,
        consent_version: consentVersion,
      }),
    },
  );
}

export function pauseMyReadyToMoveParticipation(
  accessToken: string,
): Promise<ReadyToMoveStatus> {
  return requestJson<ReadyToMoveStatus>(
    "/api/v1/users/me/ready-to-move/pause",
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function reactivateMyReadyToMoveParticipation(
  accessToken: string,
): Promise<ReadyToMoveStatus> {
  return requestJson<ReadyToMoveStatus>(
    "/api/v1/users/me/ready-to-move/reactivate",
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function withdrawMyReadyToMoveParticipation(
  accessToken: string,
): Promise<ReadyToMoveStatus> {
  return requestJson<ReadyToMoveStatus>(
    "/api/v1/users/me/ready-to-move/withdraw",
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function updateMyProfile(
  accessToken: string,
  changes: UserProfileUpdate,
): Promise<UserProfile> {
  return requestJson<UserProfile>("/api/v1/users/me", {
    method: "PATCH",
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
    body: JSON.stringify(changes),
  });
}

export function createContactRequest(
  accessToken: string,
  listingId: number,
  matchExposureId?: number | null,
  matchReview?: string | null,
): Promise<ContactRequest> {
  const query = new URLSearchParams();
  if (matchExposureId != null) {
    query.set("match_exposure_id", String(matchExposureId));
  }
  const queryString = query.toString();
  return requestJson<ContactRequest>(
    `/api/v1/listings/${listingId}/contact-requests${
      queryString === "" ? "" : `?${queryString}`
    }`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
        ...(matchReview ? { "X-Match-Review": matchReview } : {}),
      },
    },
  );
}

export function getMyContactRequests(
  accessToken: string,
): Promise<ContactRequest[]> {
  return requestJson<ContactRequest[]>("/api/v1/users/me/contact-requests", {
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
}

export function getReceivedContactRequests(
  accessToken: string,
): Promise<ContactRequest[]> {
  return requestJson<ContactRequest[]>(
    "/api/v1/users/me/received-requests",
    {
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function getLandlordPerformanceAnalytics(
  accessToken: string,
  filters: LandlordPerformanceAnalyticsFilters,
): Promise<LandlordPerformanceAnalytics> {
  const query = new URLSearchParams({
    start_date: filters.start_date,
    end_date: filters.end_date,
    grain: filters.grain,
  });
  if (filters.listing_id !== undefined) {
    query.set("listing_id", String(filters.listing_id));
  }
  if (filters.property_listing_id !== undefined) {
    query.set("property_listing_id", String(filters.property_listing_id));
  }
  return requestJson<LandlordPerformanceAnalytics>(
    `/api/v1/users/me/performance-analytics?${query.toString()}`,
    {
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function getMyLeads(accessToken: string): Promise<Lead[]> {
  return requestJson<Lead[]>("/api/v1/users/me/leads", {
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
}

export function getMyLeadSummary(
  accessToken: string,
): Promise<LeadConversionSummary> {
  return requestJson<LeadConversionSummary>(
    "/api/v1/users/me/leads/summary",
    {
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function getMyLead(
  accessToken: string,
  leadId: number,
): Promise<LeadDetail> {
  return requestJson<LeadDetail>(`/api/v1/users/me/leads/${leadId}`, {
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
}

export function updateMyLeadStage(
  accessToken: string,
  leadId: number,
  stage: LeadStage,
  note?: string,
): Promise<LeadDetail> {
  return requestJson<LeadDetail>(
    `/api/v1/users/me/leads/${leadId}/stage`,
    {
      method: "PATCH",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ stage, note }),
    },
  );
}

export function recordMyLeadRental(
  accessToken: string,
  leadId: number,
  note?: string,
): Promise<LeadDetail> {
  return requestJson<LeadDetail>(
    `/api/v1/users/me/leads/${leadId}/rental`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ note }),
    },
  );
}

export function recordMyLeadUnsuccessful(
  accessToken: string,
  leadId: number,
  reason: string,
): Promise<LeadDetail> {
  return requestJson<LeadDetail>(
    `/api/v1/users/me/leads/${leadId}/unsuccessful`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ reason }),
    },
  );
}

export function getMyLeadEnquiries(
  accessToken: string,
): Promise<TenantLead[]> {
  return requestJson<TenantLead[]>("/api/v1/users/me/lead-enquiries", {
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
}

export function getMyLeadEnquiry(
  accessToken: string,
  leadId: number,
): Promise<TenantLeadDetail> {
  return requestJson<TenantLeadDetail>(
    `/api/v1/users/me/lead-enquiries/${leadId}`,
    {
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function getAdminLeadDisputes(
  accessToken: string,
): Promise<AdminLeadDispute[]> {
  return requestJson<AdminLeadDispute[]>("/api/v1/admin/lead-disputes", {
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
}

export function resolveAdminLeadDispute(
  accessToken: string,
  leadId: number,
  stage: LeadResolutionStage,
  note: string,
): Promise<LeadDetail> {
  return requestJson<LeadDetail>(`/api/v1/admin/leads/${leadId}/stage`, {
    method: "PATCH",
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
    body: JSON.stringify({ stage, note }),
  });
}

export function dismissAdminLeadDispute(
  accessToken: string,
  leadId: number,
  reason: string,
): Promise<LeadDetail> {
  return requestJson<LeadDetail>(
    `/api/v1/admin/leads/${leadId}/dismiss-dispute`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ reason }),
    },
  );
}

export function cancelContactRequest(
  accessToken: string,
  requestId: number,
): Promise<ContactRequest> {
  return requestJson<ContactRequest>(`/api/v1/contact-requests/${requestId}`, {
    method: "PATCH",
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
    body: JSON.stringify({ status: "cancelled" }),
  });
}

export function respondToContactRequest(
  accessToken: string,
  requestId: number,
  status: "approved" | "rejected",
): Promise<ContactRequest> {
  return requestJson<ContactRequest>(`/api/v1/contact-requests/${requestId}`, {
    method: "PATCH",
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
    body: JSON.stringify({ status }),
  });
}

export function getMyConversations(
  accessToken: string,
): Promise<Conversation[]> {
  return requestJson<Conversation[]>("/api/v1/users/me/conversations", {
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
}

export async function getConversationSummaries(
  accessToken: string, options: { before?: number; conversationId?: number; signal?: AbortSignal } = {},
): Promise<{ items: Conversation[]; next_cursor: number | null }> {
  const query = new URLSearchParams();
  if (options.before !== undefined) query.set("before", String(options.before));
  if (options.conversationId !== undefined) query.set("conversation_id", String(options.conversationId));
  try {
    const page = await requestJson<{ items: Conversation[]; next_cursor: number | null }>(
      "/api/v1/users/me/conversation-summaries?" + query,
      { signal: options.signal, headers: { Authorization: `Bearer ${accessToken}` } },
    );
    if (Array.isArray(page.items)) return page;
  } catch (error) {
    if (!(error instanceof ApiError) || ![404, 405].includes(error.statusCode)) throw error;
  }
  if (options.before !== undefined || options.conversationId !== undefined) return { items: [], next_cursor: null };
  return { items: await getMyConversations(accessToken), next_cursor: null };
}

export function getConversationMessages(
  accessToken: string,
  conversationId: number,
): Promise<ConversationMessage[]> {
  return requestJson<ConversationMessage[]>(
    `/api/v1/conversations/${conversationId}/messages`,
    {
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function sendConversationMessage(
  accessToken: string,
  conversationId: number,
  content: string,
): Promise<ConversationMessage> {
  return requestJson<ConversationMessage>(
    `/api/v1/conversations/${conversationId}/messages`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ content }),
    },
  );
}

export function markConversationMessageRead(
  accessToken: string,
  conversationId: number,
  messageId: number,
): Promise<ConversationMessage> {
  return requestJson<ConversationMessage>(
    `/api/v1/conversations/${conversationId}/messages/${messageId}/read`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function getWhatsAppStatus(
  accessToken: string,
): Promise<WhatsAppStatus> {
  return requestJson<WhatsAppStatus>("/api/v1/users/me/whatsapp", {
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
}

export function startWhatsAppVerification(
  accessToken: string,
  phoneNumber: string,
): Promise<{ detail: string }> {
  return requestJson<{ detail: string }>(
    "/api/v1/users/me/whatsapp/verification",
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ phone_number: phoneNumber, consent: true }),
    },
  );
}

export function confirmWhatsAppVerification(
  accessToken: string,
  code: string,
): Promise<WhatsAppStatus> {
  return requestJson<WhatsAppStatus>(
    "/api/v1/users/me/whatsapp/verification/confirm",
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ code }),
    },
  );
}

export function startAccountPhoneVerification(
  accessToken: string,
): Promise<{ detail: string }> {
  return requestJson<{ detail: string }>(
    "/api/v1/users/me/phone-verification",
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ consent: true }),
    },
  );
}

export function unlinkWhatsApp(accessToken: string): Promise<WhatsAppStatus> {
  return requestJson<WhatsAppStatus>("/api/v1/users/me/whatsapp", {
    method: "DELETE",
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
}

export function retryWhatsAppDelivery(
  accessToken: string,
  conversationId: number,
  messageId: number,
): Promise<ConversationMessage> {
  return requestJson<ConversationMessage>(
    `/api/v1/conversations/${conversationId}/messages/${messageId}/whatsapp/retry`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function getAssistantConversations(
  accessToken: string,
): Promise<AssistantConversation[]> {
  return requestJson<AssistantConversation[]>("/api/v1/assistant/conversations", {
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
}

export function createAssistantConversation(
  accessToken: string,
  assistantRole: AssistantRole,
): Promise<AssistantConversation> {
  return requestJson<AssistantConversation>(
    "/api/v1/assistant/conversations",
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ assistant_role: assistantRole }),
    },
  );
}

export function getAssistantConversation(
  accessToken: string,
  conversationId: number,
): Promise<AssistantConversationDetail> {
  return requestJson<AssistantConversationDetail>(
    `/api/v1/assistant/conversations/${conversationId}`,
    {
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function sendAssistantMessage(
  accessToken: string,
  conversationId: number,
  content: string,
): Promise<AssistantMessage> {
  return requestJson<AssistantMessage>(
    `/api/v1/assistant/conversations/${conversationId}/messages`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ content }),
    },
  );
}

export function confirmAssistantListing(
  accessToken: string,
  conversationId: number,
): Promise<{ conversation_id: number; listing: Listing }> {
  return requestJson<{ conversation_id: number; listing: Listing }>(
    `/api/v1/assistant/conversations/${conversationId}/confirm-listing`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function createSavedSearch(
  accessToken: string,
  payload: SavedSearchCreateRequest,
): Promise<SavedSearch> {
  return requestJson<SavedSearch>("/api/v1/users/me/saved-searches", {
    method: "POST",
    headers: {
      Authorization: "Bearer " + accessToken,
    },
    body: JSON.stringify(payload),
  });
}

export function getMySavedSearches(
  accessToken: string,
): Promise<SavedSearch[]> {
  return requestJson<SavedSearch[]>("/api/v1/users/me/saved-searches", {
    headers: {
      Authorization: "Bearer " + accessToken,
    },
  });
}

export function deleteSavedSearch(
  accessToken: string,
  savedSearchId: number,
): Promise<void> {
  return requestJson<void>(
    `/api/v1/users/me/saved-searches/${savedSearchId}`,
    {
      method: "DELETE",
      headers: {
        Authorization: "Bearer " + accessToken,
      },
    },
  );
}

export function updateSavedSearchAlerts(
  accessToken: string,
  savedSearchId: number,
  alertsEnabled: boolean,
): Promise<SavedSearch> {
  return requestJson<SavedSearch>(
    `/api/v1/users/me/saved-searches/${savedSearchId}/alerts`,
    {
      method: "PATCH",
      headers: {
        Authorization: "Bearer " + accessToken,
      },
      body: JSON.stringify({ alerts_enabled: alertsEnabled }),
    },
  );
}

export function getMySavedListings(accessToken: string, signal?: AbortSignal): Promise<Listing[]> {
  return requestJson<Listing[]>("/api/v1/users/me/saved-listings", {
    signal,
    headers: {
      Authorization: "Bearer " + accessToken,
    },
  });
}

export type PublicInterestOpportunity = Omit<InterestOpportunity,
  "available_units" | "max_active_registrations" | "active_registration_count" | "waitlist_count"
> & { public_action?: "register_interest" | null };

export function getPublicInterestOpportunities(signal?: AbortSignal): Promise<PublicInterestOpportunity[]> {
  return requestJson<PublicInterestOpportunity[]>("/api/v1/interest-opportunities", { signal });
}

export function getMyInterestOpportunities(
  accessToken: string,
): Promise<InterestOpportunity[]> {
  return requestJson<InterestOpportunity[]>(
    "/api/v1/users/me/interest-opportunities",
    {
      headers: { Authorization: "Bearer " + accessToken },
    },
  );
}

export function saveInterestOpportunity(
  accessToken: string,
  listingId: number,
  payload: InterestOpportunityRequest,
): Promise<InterestOpportunity> {
  return requestJson<InterestOpportunity>(
    `/api/v1/listings/${listingId}/interest-opportunity`,
    {
      method: "PUT",
      headers: { Authorization: "Bearer " + accessToken },
      body: JSON.stringify(payload),
    },
  );
}

export function closeInterestOpportunity(
  accessToken: string,
  opportunityId: number,
): Promise<InterestOpportunity> {
  return requestJson<InterestOpportunity>(
    `/api/v1/interest-opportunities/${opportunityId}/close`,
    {
      method: "POST",
      headers: { Authorization: "Bearer " + accessToken },
    },
  );
}

export function createRentalInterest(
  accessToken: string,
  opportunityId: number,
  payload: RentalInterestCreateRequest,
): Promise<RentalInterest> {
  return requestJson<RentalInterest>(
    `/api/v1/interest-opportunities/${opportunityId}/interests`,
    {
      method: "POST",
      headers: { Authorization: "Bearer " + accessToken },
      body: JSON.stringify(payload),
    },
  );
}

export function getMyRentalInterests(
  accessToken: string,
  signal?: AbortSignal,
): Promise<RentalInterest[]> {
  return requestJson<RentalInterest[]>("/api/v1/users/me/rental-interests", {
    signal,
    headers: { Authorization: "Bearer " + accessToken },
  });
}

export function withdrawRentalInterest(
  accessToken: string,
  interestId: number,
): Promise<RentalInterest> {
  return requestJson<RentalInterest>(
    `/api/v1/rental-interests/${interestId}/withdraw`,
    {
      method: "POST",
      headers: { Authorization: "Bearer " + accessToken },
    },
  );
}

export function renewRentalInterest(
  accessToken: string,
  interestId: number,
  joinWaitlist = false,
): Promise<RentalInterest> {
  return requestJson<RentalInterest>(
    `/api/v1/rental-interests/${interestId}/renew`,
    {
      method: "POST",
      headers: { Authorization: "Bearer " + accessToken },
      body: JSON.stringify({ join_waitlist: joinWaitlist }),
    },
  );
}

export function getReceivedRentalInterests(
  accessToken: string,
  filters: ReceivedRentalInterestFilters = {},
): Promise<LandlordRentalInterest[]> {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (Array.isArray(value)) {
      value.forEach((item) => params.append(key, item));
    } else if (value !== undefined && value !== "") {
      params.set(key, String(value));
    }
  }
  const query = params.toString();
  return requestJson<LandlordRentalInterest[]>(
    `/api/v1/users/me/received-rental-interests${query === "" ? "" : `?${query}`}`,
    {
      headers: { Authorization: "Bearer " + accessToken },
    },
  );
}

export function updateRentalInterestStatus(
  accessToken: string,
  interestId: number,
  status: "contacted" | "invited_to_apply" | "converted",
): Promise<LandlordRentalInterest> {
  return requestJson<LandlordRentalInterest>(
    `/api/v1/rental-interests/${interestId}/status`,
    {
      method: "PATCH",
      headers: { Authorization: "Bearer " + accessToken },
      body: JSON.stringify({ status }),
    },
  );
}

export function getMyNotificationHistory(
  accessToken: string,
  limit = 20,
  offset = 0,
): Promise<NotificationHistoryPage> {
  const params = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  return requestJson<NotificationHistoryPage>(
    `/api/v1/users/me/notifications/history?${params.toString()}`,
    {
      headers: { Authorization: "Bearer " + accessToken },
    },
  );
}

export function getMyUnreadNotificationCount(
  accessToken: string,
): Promise<NotificationUnreadCount> {
  return requestJson<NotificationUnreadCount>(
    "/api/v1/users/me/notifications/unread-count",
    {
      headers: { Authorization: "Bearer " + accessToken },
    },
  );
}

export function markNotificationRead(
  accessToken: string,
  notificationId: number,
): Promise<Notification> {
  return requestJson<Notification>(
    `/api/v1/users/me/notifications/${notificationId}/read`,
    {
      method: "PATCH",
      headers: { Authorization: "Bearer " + accessToken },
    },
  );
}

export function markAllNotificationsRead(
  accessToken: string,
): Promise<NotificationMarkAllReadResult> {
  return requestJson<NotificationMarkAllReadResult>(
    "/api/v1/users/me/notifications/read-all",
    {
      method: "PATCH",
      headers: { Authorization: "Bearer " + accessToken },
    },
  );
}

export function getMyNotificationPreferences(
  accessToken: string,
): Promise<NotificationPreferences> {
  return requestJson<NotificationPreferences>(
    "/api/v1/users/me/notification-preferences",
    {
      headers: { Authorization: "Bearer " + accessToken },
    },
  );
}

export function updateMyNotificationPreference(
  accessToken: string,
  eventCategory: NotificationPreferenceCategory,
  channel: NotificationPreferenceChannel,
  enabled: boolean,
): Promise<NotificationPreferences> {
  return requestJson<NotificationPreferences>(
    `/api/v1/users/me/notification-preferences/${eventCategory}/${channel}`,
    {
      method: "PUT",
      headers: { Authorization: "Bearer " + accessToken },
      body: JSON.stringify({
        enabled,
        consent_accepted: enabled,
      }),
    },
  );
}

export function updateMyNotificationSchedule(
  accessToken: string,
  schedule: NotificationDeliverySchedule,
): Promise<NotificationPreferences> {
  return requestJson<NotificationPreferences>(
    "/api/v1/users/me/notification-schedule",
    {
      method: "PUT",
      headers: { Authorization: "Bearer " + accessToken },
      body: JSON.stringify(schedule),
    },
  );
}

export function getAdminNotificationMetrics(
  accessToken: string,
): Promise<NotificationOperationsMetrics> {
  return requestJson<NotificationOperationsMetrics>(
    "/api/v1/admin/notifications/metrics",
    { headers: { Authorization: "Bearer " + accessToken } },
  );
}

export function getAdminNotifications(
  accessToken: string,
  status?: "pending" | "processing" | "sent" | "failed" | "cancelled",
  limit = 50,
): Promise<AdminNotificationRecord[]> {
  const query = new URLSearchParams({ limit: String(limit) });
  if (status !== undefined) {
    query.set("status", status);
  }
  return requestJson<AdminNotificationRecord[]>(
    `/api/v1/admin/notifications?${query.toString()}`,
    { headers: { Authorization: "Bearer " + accessToken } },
  );
}

export function getAdminNotificationEvents(
  accessToken: string,
  limit = 50,
): Promise<AdminNotificationOutboxEvent[]> {
  const query = new URLSearchParams({ limit: String(limit) });
  return requestJson<AdminNotificationOutboxEvent[]>(
    `/api/v1/admin/notifications/events?${query.toString()}`,
    { headers: { Authorization: "Bearer " + accessToken } },
  );
}

export function getSavedListingStatus(
  accessToken: string,
  listingId: number,
): Promise<SavedListingStatus> {
  return requestJson<SavedListingStatus>(
    `/api/v1/users/me/saved-listings/${listingId}`,
    {
      headers: {
        Authorization: "Bearer " + accessToken,
      },
    },
  );
}

export function saveListing(
  accessToken: string,
  listingId: number,
): Promise<SavedListingStatus> {
  return requestJson<SavedListingStatus>(
    `/api/v1/users/me/saved-listings/${listingId}`,
    {
      method: "PUT",
      headers: {
        Authorization: "Bearer " + accessToken,
      },
    },
  );
}

export function deleteSavedListing(
  accessToken: string,
  listingId: number,
): Promise<void> {
  return requestJson<void>(
    `/api/v1/users/me/saved-listings/${listingId}`,
    {
      method: "DELETE",
      headers: {
        Authorization: "Bearer " + accessToken,
      },
    },
  );
}

export function createReview(
  accessToken: string,
  payload: ReviewCreateRequest,
): Promise<Review> {
  return requestJson<Review>("/api/v1/users/me/reviews", {
    method: "POST",
    headers: {
      Authorization: "Bearer " + accessToken,
    },
    body: JSON.stringify(payload),
  });
}

export function getMyReviews(accessToken: string): Promise<Review[]> {
  return requestJson<Review[]>("/api/v1/users/me/reviews", {
    headers: {
      Authorization: "Bearer " + accessToken,
    },
  });
}

export function getAreas(search?: string, signal?: AbortSignal): Promise<Area[]> {
  const query = search?.trim();
  const path =
    query === undefined || query === ""
      ? "/api/v1/areas"
      : `/api/v1/areas?search=${encodeURIComponent(query)}`;
  return requestJson<Area[]>(path, { signal });
}

export function resolveArea(
  accessToken: string,
  name: string,
): Promise<Area> {
  return requestJson<Area>("/api/v1/areas/resolve", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
    body: JSON.stringify({ name }),
  });
}

export function getAmenities(signal?: AbortSignal): Promise<Amenity[]> {
  return requestJson<Amenity[]>("/api/v1/amenities", { signal });
}

export type PropertyLocation = {
  source: "manual" | "owner_coordinates" | "google_street_selection";
  google_place_id?: string | null;
  latitude?: number | null;
  longitude?: number | null;
  suburb?: string | null;
  city?: string | null;
  postal_code?: string | null;
};

export type RoomAdvertisementDefaults = {
  room_type?: ListingCreateRequest["room_type"] | null;
  monthly_rent?: string | null;
  deposit_amount?: string | null;
  description?: string | null;
  amenity_ids?: number[] | null;
  pricing_basis?: "whole_room_month";
};

export type InventoryProperty = {
  location?: PropertyLocation | null;
  facility_ids?: number[] | null;
  space_counts?: {
    active_managed_spaces: number;
    spaces_with_open_vacancies: number;
    spaces_with_current_occupancies: number;
    spaces_without_recorded_rental_status?: number;
  };
  property_id: number;
  name: string;
  area_id: number | null;
  private_address: string | null;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
  row_version: number;
};

export type InventoryRoom = {
  advertisement_defaults?: RoomAdvertisementDefaults | null;
  rentable_space_id: number;
  property_id: number | null;
  name: string;
  kind: "unit";
  space_key: string | null;
  listing_id: number | null;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
  row_version: number;
  membership_state: "provisional" | "confirmed";
};

export type RoomRentalState = {
  as_of_date: string;
  listing_status: "pending" | "active" | "taken" | "expired" | "removed" | "draft" | "closed" | null;
  listing_room_type?: string | null;
  listing_monthly_rent?: string | null;
  active_vacancy: {
    vacancy_id: number;
    status: "upcoming" | "open" | "paused";
    availability_date: string;
    expires_at: string | null;
  } | null;
  current_occupancy: boolean | null;
  future_occupancy: boolean | null;
  confirmed_vacant?: boolean | null;
  publicly_advertised?: boolean | null;
  reconciliation_required: boolean;
  reconciliation_reasons: Array<
    "provisional_membership" | "property_unavailable" | "active_room_under_archived_property"
    | "legacy_listing_missing" | "listing_ownership_mismatch" | "filled_vacancy_missing_occupancy"
    | "legacy_occupancy_unconfirmed" | "archived_room_with_activity"
  >;
};

export type VacancyPreparation = {
  rentable_space_id: number;
  listing_id: number | null;
  room_version: number;
  as_of_date: string;
  eligible: boolean;
  reasons: string[];
  publication_gate: boolean;
  active_vacancy: RoomRentalState["active_vacancy"];
  current_occupancy: boolean | null;
  future_occupancy: boolean | null;
  earliest_availability_date: string | null;
  legacy_visibility_impact: boolean;
  reviewed_rental_state: string | null;
};

export type UpcomingVacancyBatch = {
  client_request_id: string;
  confirmed: true;
  defaults: { availability_date: string; monthly_rent: string };
  targets: Array<{
    rentable_space_id: number;
    listing_id: number;
    expected_room_version: number;
    expected_rental_state: string;
    overrides?: Partial<UpcomingVacancyBatch["defaults"]>;
  }>;
};

export type UpcomingVacancyResult = {
  property_id: number;
  client_request_id: string;
  outcome: "created" | "replayed";
  requested_count: number;
  created_count: number;
  replayed_count: number;
  vacancies: Array<{ rentable_space_id: number; listing_id: number; vacancy_id: number; initial_status: "upcoming" }>;
};

export type InventoryRoomRead = InventoryRoom & {
  rental_state: RoomRentalState;
  vacancy_preparation?: VacancyPreparation;
};

export type InventorySummary = {
  property_id: number | null;
  active_properties: number;
  archived_properties: number;
  total_spaces: number;
  active_managed_spaces: number;
  archived_spaces: number;
  provisional_spaces: number;
  linked_spaces: number;
  unlinked_spaces: number;
  spaces_with_open_vacancies: number;
  spaces_with_upcoming_vacancies: number;
  spaces_with_paused_vacancies: number;
  spaces_with_current_occupancies: number;
  spaces_without_recorded_rental_status?: number;
  spaces_without_active_vacancy: number;
  spaces_requiring_reconciliation: number;
};

export type InventoryPortfolioSummary = InventorySummary & {
  unmapped_legacy_listings: number;
  invalid_listing_links: number;
  reconciliation_incomplete: boolean;
};

type InventoryPage<T> = { items: T[]; next_cursor: number | null };
type InventoryPageOptions = { limit: number; cursor: number | null; archived?: boolean };
type InventoryRoomOptions = InventoryPageOptions & { propertyId?: number; provisional?: boolean; vacancyPreparation?: boolean; managementStatus?: boolean };

function inventoryRead(accessToken: string, signal?: AbortSignal): RequestInit {
  return {
    cache: "no-store",
    signal,
    headers: { Authorization: `Bearer ${accessToken}` },
  };
}

function inventoryPageQuery({ limit, cursor, archived }: InventoryPageOptions): URLSearchParams {
  const query = new URLSearchParams({ limit: String(limit) });
  if (cursor !== null) query.set("cursor", String(cursor));
  if (archived !== undefined) query.set("archived", String(archived));
  return query;
}

export function getMyInventorySummary(
  accessToken: string, propertyId?: undefined, signal?: AbortSignal,
): Promise<InventoryPortfolioSummary>;
export function getMyInventorySummary(
  accessToken: string, propertyId: number, signal?: AbortSignal,
): Promise<InventorySummary>;
export function getMyInventorySummary(
  accessToken: string,
  propertyId?: number,
  signal?: AbortSignal,
): Promise<InventorySummary> {
  const path = propertyId === undefined
    ? "/api/v1/users/me/inventory/summary"
    : `/api/v1/users/me/properties/${propertyId}/summary`;
  return requestJson<InventorySummary>(path, inventoryRead(accessToken, signal));
}

export function getMyProperties(
  accessToken: string,
  { spaceCounts, search, ...options }: InventoryPageOptions & { spaceCounts?: boolean; search?: string },
  signal?: AbortSignal,
): Promise<InventoryPage<InventoryProperty>> {
  const query = inventoryPageQuery(options);
  if (spaceCounts) query.set("space_counts", "true");
  if (search?.trim()) query.set("query", search.trim());
  return requestJson<InventoryPage<InventoryProperty>>(
    `/api/v1/users/me/properties?${query}`,
    inventoryRead(accessToken, signal),
  );
}

export type InventorySnapshot<T> = { data: T; etag: string | null };
export type PropertyFields = Pick<InventoryProperty, "name" | "area_id" | "private_address" | "location" | "facility_ids">;
type InventoryCreateProperty = PropertyFields & { client_request_id: string };
export type InventoryRoomDeclaration = {
  name: string;
  space_key: string;
  client_request_id: string;
  advertisement_defaults?: RoomAdvertisementDefaults;
};
type InventoryCreateRoom = InventoryRoomDeclaration & { confirmed: true };

export type InventoryBulkRegistrationRequest = { confirmed: true; rooms: InventoryRoomDeclaration[] };
export type InventoryBulkRegistrationResponse = {
  property_id: number;
  requested_count: number;
  created_count: number;
  replayed_count: number;
  rooms: InventoryRoom[];
};

export type InventoryBulkIssueCode =
  | "duplicate_space_key" | "duplicate_client_request_id"
  | "space_key_conflict" | "client_request_id_conflict" | "mixed_replay" | "registration_conflict";

export type InventoryBulkRegistrationError =
  | { code: "invalid_bulk_registration" | "bulk_registration_conflict"; issues: {
      code: InventoryBulkIssueCode; item_indices: number[]; message: string;
    }[] }
  | { loc: (string | number)[]; msg: string; type: string }[];
export type BulkAdvertisementDefaults = Partial<Required<Pick<ListingCreateRequest,
  "description" | "room_type" | "monthly_rent" | "deposit_amount" | "amenities">>>;
export type BulkAdvertisementDetails = BulkAdvertisementDefaults & Pick<ListingCreateRequest,
  "title" | "area_id" | "address" | "date_available" | "latitude" | "longitude" | "google_place_id">;
export type BulkAdvertisementRequest = {
  client_request_id: string;
  confirmed: true;
  defaults: BulkAdvertisementDefaults;
  targets: { rentable_space_id: number; expected_room_version: number; details: BulkAdvertisementDetails }[];
};
export type BulkAdvertisementResponse = {
  property_id: number;
  client_request_id: string;
  outcome: "created" | "replayed";
  requested_count: number;
  created_count: number;
  replayed_count: number;
  drafts: { rentable_space_id: number; listing_id: number; initial_status: "draft" }[];
};
export type BulkAdvertisementIssue = { code: string; item_indices: number[]; field?: string };
export type BulkAdvertisementError = {
  code: "invalid_draft_batch" | "draft_batch_conflict" | "request_identity_conflict";
  issues: BulkAdvertisementIssue[];
};

type InventoryConfirmRoom = { property_id: number; space_key: string; confirmed: true };

const inventoryPropertiesPath = "/api/v1/users/me/properties";
const inventorySpacesPath = "/api/v1/users/me/rentable-spaces";

async function inventoryResource<T>(path: string, init: RequestInit): Promise<InventorySnapshot<T>> {
  let etag: string | null = null;
  const data = await requestJson<T>(path, init, (headers) => { etag = headers.get("ETag"); });
  return { data, etag };
}

function inventoryWrite(
  accessToken: string, method: "POST" | "PATCH", payload: object,
  snapshot?: InventorySnapshot<{ row_version: number }>,
): RequestInit {
  const headers = new Headers({ Authorization: "Bearer " + accessToken });
  if (snapshot !== undefined) {
    const expected = '"' + snapshot.data.row_version + '"';
    if (snapshot.etag !== expected) {
      throw new ApiError("Load the latest saved version before making changes.", 428);
    }
    headers.set("If-Match", snapshot.etag);
  }
  return { cache: "no-store", method, headers, body: JSON.stringify(payload) };
}

export function getMyProperty(
  accessToken: string, propertyId: number, signal?: AbortSignal,
): Promise<InventorySnapshot<InventoryProperty>> {
  return inventoryResource(inventoryPropertiesPath + "/" + propertyId, inventoryRead(accessToken, signal));
}

export function getMyInventoryRoom(
  accessToken: string, roomId: number, signal?: AbortSignal,
): Promise<InventorySnapshot<InventoryRoomRead>> {
  return inventoryResource(inventorySpacesPath + "/" + roomId, inventoryRead(accessToken, signal));
}

export async function createMyProperty(accessToken: string, payload: InventoryCreateProperty) {
  return inventoryResource<InventoryProperty>(inventoryPropertiesPath, inventoryWrite(accessToken, "POST", payload));
}

export function changeMyPropertyLifecycle(
  accessToken: string, snapshot: InventorySnapshot<InventoryProperty>, action: "archive" | "restore",
) {
  return inventoryResource<InventoryProperty>(
    inventoryPropertiesPath + "/" + snapshot.data.property_id + "/" + action,
    inventoryWrite(accessToken, "POST", { confirmed: true }, snapshot),
  );
}

export function changeMyRoomLifecycle(
  accessToken: string, snapshot: InventorySnapshot<InventoryRoom>, action: "archive" | "restore",
) {
  return inventoryResource<InventoryRoom>(
    inventorySpacesPath + "/" + snapshot.data.rentable_space_id + "/" + action,
    inventoryWrite(accessToken, "POST", { confirmed: true }, snapshot),
  );
}

export async function updateMyProperty(
  accessToken: string, snapshot: InventorySnapshot<InventoryProperty>, payload: Partial<PropertyFields>,
) {
  return inventoryResource<InventoryProperty>(
    inventoryPropertiesPath + "/" + snapshot.data.property_id,
    inventoryWrite(accessToken, "PATCH", payload, snapshot),
  );
}

export async function createMyInventoryRoom(accessToken: string, propertyId: number, payload: InventoryCreateRoom) {
  return inventoryResource<InventoryRoom>(
    inventoryPropertiesPath + "/" + propertyId + "/rentable-spaces", inventoryWrite(accessToken, "POST", payload),
  );
}

export function registerMyInventoryRooms(
  accessToken: string, propertyId: number, payload: InventoryBulkRegistrationRequest,
) {
  return requestJson<InventoryBulkRegistrationResponse>(
    inventoryPropertiesPath + "/" + propertyId + "/rentable-spaces/bulk",
    { ...inventoryWrite(accessToken, "POST", payload), signal: AbortSignal.timeout(30_000) },
  );
}

export async function createMyBulkAdvertisementDrafts(
  accessToken: string, propertyId: number, payload: BulkAdvertisementRequest, signal: AbortSignal,
) {
  let status = 0;
  const result = await requestJson<BulkAdvertisementResponse>(
    inventoryPropertiesPath + "/" + propertyId + "/listing-drafts/bulk",
    { ...inventoryWrite(accessToken, "POST", payload), signal },
    (_headers, responseStatus) => { status = responseStatus; },
  );
  return { status, result };
}

export async function updateMyInventoryRoom(
  accessToken: string, snapshot: InventorySnapshot<InventoryRoom>, payload: Pick<InventoryRoom, "name">,
) {
  return inventoryResource<InventoryRoom>(
    inventorySpacesPath + "/" + snapshot.data.rentable_space_id,
    inventoryWrite(accessToken, "PATCH", payload, snapshot),
  );
}

export async function confirmMyInventoryRoom(
  accessToken: string, snapshot: InventorySnapshot<InventoryRoom>, payload: InventoryConfirmRoom,
) {
  return inventoryResource<InventoryRoom>(
    inventorySpacesPath + "/" + snapshot.data.rentable_space_id + "/confirm-membership",
    inventoryWrite(accessToken, "POST", payload, snapshot),
  );
}

export async function getMyPropertyCover(accessToken: string, propertyId: number, signal?: AbortSignal): Promise<Blob | null> {
  const response = await fetch(buildApiUrl(`/api/v1/users/me/properties/${propertyId}/cover-photo`), {
    headers: { Authorization: `Bearer ${accessToken}` }, cache: "no-store", signal,
  });
  if (response.status === 404) return null;
  if (!response.ok) throw new ApiError("The cover photo could not be loaded.", response.status);
  if (!response.headers.get("content-type")?.startsWith("image/")) return null;
  return response.blob();
}

export function uploadMyPropertyCover(accessToken: string, propertyId: number, photo: File, signal?: AbortSignal) {
  const body = new FormData();
  body.append("photo", photo);
  return requestJson<void>(`/api/v1/users/me/properties/${propertyId}/cover-photo`, {
    method: "PUT", headers: { Authorization: `Bearer ${accessToken}` }, body, signal,
  });
}

export function deleteMyPropertyCover(accessToken: string, propertyId: number, signal?: AbortSignal) {
  return requestJson<void>(`/api/v1/users/me/properties/${propertyId}/cover-photo`, {
    method: "DELETE", headers: { Authorization: `Bearer ${accessToken}` }, signal,
  });
}

export function updateMyPropertyRoomDefaults(
  accessToken: string, propertyId: number,
  rooms: Pick<InventoryRoom, "rentable_space_id" | "row_version">[],
  defaults: RoomAdvertisementDefaults, signal?: AbortSignal,
) {
  return requestJson<InventoryRoom[]>(`/api/v1/users/me/properties/${propertyId}/room-defaults`, {
    method: "PATCH", headers: { Authorization: `Bearer ${accessToken}` },
    body: JSON.stringify({ rooms, defaults }), signal,
  });
}

export function getMyInventoryRooms(
  accessToken: string,
  { propertyId, provisional, vacancyPreparation, managementStatus, ...options }: InventoryRoomOptions,
  signal?: AbortSignal,
): Promise<InventoryPage<InventoryRoomRead>> {
  const query = inventoryPageQuery(options);
  if (propertyId !== undefined) query.set("property_id", String(propertyId));
  if (provisional !== undefined) query.set("provisional", String(provisional));
  if (vacancyPreparation) query.set("vacancy_preparation", "true");
  if (managementStatus) query.set("management_status", "true");
  return requestJson<InventoryPage<InventoryRoomRead>>(
    `/api/v1/users/me/rentable-spaces?${query}`,
    inventoryRead(accessToken, signal),
  );
}

export function createMyUpcomingVacancies(
  accessToken: string, propertyId: number, payload: UpcomingVacancyBatch, signal: AbortSignal,
) {
  return requestJson<UpcomingVacancyResult>(
    inventoryPropertiesPath + "/" + propertyId + "/vacancies/bulk",
    { ...inventoryWrite(accessToken, "POST", payload), signal: AbortSignal.any([signal, AbortSignal.timeout(30_000)]) },
  );
}

export function getMyListings(accessToken: string, signal?: AbortSignal): Promise<Listing[]> {
  return requestJson<Listing[]>("/api/v1/users/me/listings", {
    cache: "no-store",
    signal,
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
}

export function getPublicListingMapLocation(
  listingId: number,
  signal?: AbortSignal,
): Promise<PublicListingLocation> {
  return requestJson<PublicListingLocation>(
    `/api/v1/listings/${listingId}/map-location`,
    { signal },
  );
}

export type PublicListingLocation = {
  approximate_latitude: number;
  approximate_longitude: number;
};

export function createListing(
  accessToken: string,
  payload: ListingCreateRequest,
  rentableSpaceId?: number,
  signal?: AbortSignal,
  rentableSpaceVersion?: number,
): Promise<Listing> {
  return requestJson<Listing>("/api/v1/listings", {
    method: "POST",
    signal,
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
    body: JSON.stringify(rentableSpaceId === undefined ? payload : {
      ...payload, rentable_space_id: rentableSpaceId, rentable_space_version: rentableSpaceVersion,
    }),
  });
}

export function updateListing(
  accessToken: string,
  listingId: number,
  changes: ListingUpdateRequest,
): Promise<Listing> {
  return requestJson<Listing>(`/api/v1/listings/${listingId}`, {
    method: "PATCH",
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
    body: JSON.stringify(changes),
  });
}

export function submitListing(
  accessToken: string,
  listingId: number,
): Promise<Listing> {
  return requestJson<Listing>(`/api/v1/listings/${listingId}/submit`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
}

export function withdrawListing(
  accessToken: string,
  listingId: number,
): Promise<Listing> {
  return requestJson<Listing>(`/api/v1/listings/${listingId}/withdraw`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
}

export function updateListingAvailability(
  accessToken: string,
  listingId: number,
  availabilityStatus: ListingAvailability,
): Promise<Listing> {
  return requestJson<Listing>(
    `/api/v1/listings/${listingId}/availability`,
    {
      method: "PATCH",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ availability_status: availabilityStatus }),
    },
  );
}

export function createVacancy(
  accessToken: string,
  listingId: number,
  payload: VacancyCreateRequest,
): Promise<Vacancy> {
  return requestJson<Vacancy>(
    `/api/v1/listings/${listingId}/vacancies`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify(payload),
    },
  );
}

export function updateMyVacancy(
  accessToken: string,
  vacancyId: number,
  payload: VacancyUpdateRequest,
): Promise<Vacancy> {
  return requestJson<Vacancy>(`/api/v1/users/me/vacancies/${vacancyId}`, {
    method: "PATCH",
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
    body: JSON.stringify(payload),
  });
}

export function getMyVacancies(accessToken: string, signal?: AbortSignal): Promise<Vacancy[]> {
  return requestJson<Vacancy[]>("/api/v1/users/me/vacancies", {
    signal,
    cache: "no-store",
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
}

export function getMyVacancyEvents(
  accessToken: string,
  vacancyId: number,
): Promise<VacancyLifecycleEvent[]> {
  return requestJson<VacancyLifecycleEvent[]>(
    `/api/v1/users/me/vacancies/${vacancyId}/events`,
    {
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function getMyVacancyMatches(
  accessToken: string,
  vacancyId: number,
  limit = 20,
  offset = 0,
): Promise<VacancyMatchPage> {
  const query = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  return requestJson<VacancyMatchPage>(
    `/api/v1/users/me/vacancies/${vacancyId}/matches?${query.toString()}`,
    {
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function getMyRentalProfileMatches(
  accessToken: string,
  limit = 20,
  offset = 0,
): Promise<TenantVacancyMatchPage> {
  const query = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  return requestJson<TenantVacancyMatchPage>(
    `/api/v1/users/me/rental-profile/matches?${query.toString()}`,
    {
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function getMyVacancySummary(
  accessToken: string,
): Promise<VacancySummary> {
  return requestJson<VacancySummary>("/api/v1/users/me/vacancies/summary", {
    cache: "no-store",
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
}

export function fillMyVacancy(
  accessToken: string,
  vacancyId: number,
  payload: VacancyCompletionRequest,
): Promise<VacancyCompletion> {
  return requestJson<VacancyCompletion>(
    `/api/v1/users/me/vacancies/${vacancyId}/fill`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify(payload),
    },
  );
}

export function openVacancy(
  accessToken: string,
  vacancyId: number,
): Promise<Vacancy> {
  return requestJson<Vacancy>(
    `/api/v1/users/me/vacancies/${vacancyId}/open`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function pauseVacancy(
  accessToken: string,
  vacancyId: number,
): Promise<Vacancy> {
  return requestJson<Vacancy>(
    `/api/v1/users/me/vacancies/${vacancyId}/pause`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function resumeVacancy(
  accessToken: string,
  vacancyId: number,
): Promise<Vacancy> {
  return requestJson<Vacancy>(
    `/api/v1/users/me/vacancies/${vacancyId}/resume`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function cancelVacancy(
  accessToken: string,
  vacancyId: number,
): Promise<Vacancy> {
  return requestJson<Vacancy>(
    `/api/v1/users/me/vacancies/${vacancyId}/cancel`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function getListingVacancyHistory(
  accessToken: string,
  listingId: number,
): Promise<Vacancy[]> {
  return requestJson<Vacancy[]>(
    `/api/v1/users/me/listings/${listingId}/vacancies/history`,
    {
      cache: "no-store",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function uploadListingPhoto(
  accessToken: string,
  listingId: number,
  file: File,
): Promise<Listing> {
  const body = new FormData();
  body.append("photo", file);

  return requestJson<Listing>(`/api/v1/listings/${listingId}/photos`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
    body,
  });
}

export function getPendingListings(accessToken: string, signal?: AbortSignal): Promise<Listing[]> {
  return requestJson<Listing[]>("/api/v1/admin/listings/pending", {
    signal,
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
}

export function getAdminOperationsOverview(
  accessToken: string,
  signal?: AbortSignal,
): Promise<AdminOperationsOverview> {
  return requestJson<AdminOperationsOverview>("/api/v1/admin/overview", {
    signal,
    headers: { Authorization: `Bearer ${accessToken}` },
  });
}

export function getAdminMarketplaceAnalytics(
  accessToken: string,
  startDate: string,
  endDate: string,
  grain: AnalyticsGrain,
): Promise<MarketplaceAnalytics> {
  const query = new URLSearchParams({
    start_date: startDate,
    end_date: endDate,
    grain,
  });
  return requestJson<MarketplaceAnalytics>(
    `/api/v1/admin/analytics/marketplace?${query.toString()}`,
    {
      headers: { Authorization: `Bearer ${accessToken}` },
    },
  );
}

export function getAdminTenantJourneyAnalytics(
  accessToken: string,
  startDate: string,
  endDate: string,
  grain: AnalyticsGrain,
): Promise<TenantJourneyAnalytics> {
  const query = new URLSearchParams({
    start_date: startDate,
    end_date: endDate,
    grain,
  });
  return requestJson<TenantJourneyAnalytics>(
    `/api/v1/admin/analytics/tenant-journey?${query.toString()}`,
    {
      headers: { Authorization: `Bearer ${accessToken}` },
    },
  );
}

export function getAdminMatchingNotificationAnalytics(
  accessToken: string,
  startDate: string,
  endDate: string,
  grain: AnalyticsGrain,
): Promise<MatchingNotificationAnalytics> {
  const query = new URLSearchParams({
    start_date: startDate,
    end_date: endDate,
    grain,
  });
  return requestJson<MatchingNotificationAnalytics>(
    `/api/v1/admin/analytics/matching-notifications?${query.toString()}`,
    {
      headers: { Authorization: `Bearer ${accessToken}` },
    },
  );
}

export function createSupportCase(
  accessToken: string,
  request: {
    category: SupportCaseCategory;
    subject: string;
    details: string;
  },
  signal?: AbortSignal,
): Promise<SupportCaseRecord> {
  return requestJson<SupportCaseRecord>("/api/v1/support/cases", {
    method: "POST",
    signal,
    headers: { Authorization: `Bearer ${accessToken}` },
    body: JSON.stringify(request),
  });
}

export function getMySupportCases(
  accessToken: string,
  signal?: AbortSignal,
): Promise<SupportCaseRecord[]> {
  return requestJson<SupportCaseRecord[]>("/api/v1/support/cases", {
    signal,
    headers: { Authorization: `Bearer ${accessToken}` },
  });
}

export function getAdminSupportCases(
  accessToken: string,
  filters: {
    status?: SupportCaseStatus;
    category?: SupportCaseCategory;
    priority?: SupportCasePriority;
    query?: string;
  } = {},
): Promise<AdminSupportCaseRecord[]> {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== "") {
      search.set(key, String(value));
    }
  }
  const query = search.size > 0 ? `?${search.toString()}` : "";
  return requestJson<AdminSupportCaseRecord[]>(
    `/api/v1/admin/support-cases${query}`,
    { headers: { Authorization: `Bearer ${accessToken}` } },
  );
}

export function assignAdminSupportCase(
  accessToken: string,
  caseId: number,
  assignedAdminUserId: number | null,
  note?: string,
): Promise<AdminSupportCaseRecord> {
  return requestJson<AdminSupportCaseRecord>(
    `/api/v1/admin/support-cases/${caseId}/assign`,
    {
      method: "POST",
      headers: { Authorization: `Bearer ${accessToken}` },
      body: JSON.stringify({
        assigned_admin_user_id: assignedAdminUserId,
        note,
      }),
    },
  );
}

export function getAdminSupportCaseHistory(
  accessToken: string,
  caseId: number,
): Promise<SupportCaseHistoryRecord[]> {
  return requestJson<SupportCaseHistoryRecord[]>(
    `/api/v1/admin/support-cases/${caseId}/history`,
    { headers: { Authorization: `Bearer ${accessToken}` } },
  );
}

export function updateAdminSupportCase(
  accessToken: string,
  caseId: number,
  update: {
    status?: SupportCaseStatus;
    priority?: SupportCasePriority;
    note?: string;
  },
): Promise<AdminSupportCaseRecord> {
  return requestJson<AdminSupportCaseRecord>(
    `/api/v1/admin/support-cases/${caseId}`,
    {
      method: "PATCH",
      headers: { Authorization: `Bearer ${accessToken}` },
      body: JSON.stringify(update),
    },
  );
}

export function addAdminSupportCaseNote(
  accessToken: string,
  caseId: number,
  note: string,
): Promise<SupportCaseHistoryRecord[]> {
  return requestJson<SupportCaseHistoryRecord[]>(
    `/api/v1/admin/support-cases/${caseId}/notes`,
    {
      method: "POST",
      headers: { Authorization: `Bearer ${accessToken}` },
      body: JSON.stringify({ note }),
    },
  );
}

export function getAdminAbuseIndicators(
  accessToken: string,
  filters: {
    status?: AbuseIndicatorStatus;
    signal_type?: AbuseSignalType;
    priority?: "normal" | "high" | "urgent";
    subject_type?: string;
    subject_id?: string;
  } = {},
): Promise<AbuseIndicatorRecord[]> {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== "") {
      search.set(key, String(value));
    }
  }
  const query = search.size > 0 ? `?${search.toString()}` : "";
  return requestJson<AbuseIndicatorRecord[]>(
    `/api/v1/admin/abuse-indicators${query}`,
    { headers: { Authorization: `Bearer ${accessToken}` } },
  );
}

export function updateAdminAbuseIndicator(
  accessToken: string,
  indicatorId: number,
  status: AbuseIndicatorReviewStatus,
  note: string,
): Promise<AbuseIndicatorRecord> {
  return requestJson<AbuseIndicatorRecord>(
    `/api/v1/admin/abuse-indicators/${indicatorId}/status`,
    {
      method: "PATCH",
      headers: { Authorization: `Bearer ${accessToken}` },
      body: JSON.stringify({ status, note }),
    },
  );
}

export function assignAdminAbuseIndicator(
  accessToken: string,
  indicatorId: number,
  assignedAdminUserId: number | null,
  note?: string,
): Promise<AbuseIndicatorRecord> {
  return requestJson<AbuseIndicatorRecord>(
    `/api/v1/admin/abuse-indicators/${indicatorId}/assign`,
    {
      method: "POST",
      headers: { Authorization: `Bearer ${accessToken}` },
      body: JSON.stringify({
        assigned_admin_user_id: assignedAdminUserId,
        note,
      }),
    },
  );
}

export function getAdminAbuseIndicatorHistory(
  accessToken: string,
  indicatorId: number,
): Promise<AbuseIndicatorHistoryRecord[]> {
  return requestJson<AbuseIndicatorHistoryRecord[]>(
    `/api/v1/admin/abuse-indicators/${indicatorId}/history`,
    { headers: { Authorization: `Bearer ${accessToken}` } },
  );
}

export function addAdminAbuseIndicatorNote(
  accessToken: string,
  indicatorId: number,
  note: string,
): Promise<AbuseIndicatorHistoryRecord[]> {
  return requestJson<AbuseIndicatorHistoryRecord[]>(
    `/api/v1/admin/abuse-indicators/${indicatorId}/notes`,
    {
      method: "POST",
      headers: { Authorization: `Bearer ${accessToken}` },
      body: JSON.stringify({ note }),
    },
  );
}

export function getAdminAuditEvents(
  accessToken: string,
  filters: {
    actor_user_id?: number;
    action_type?: string;
    resource_type?: string;
    resource_id?: string;
    limit?: number;
    offset?: number;
  } = {},
): Promise<AdminAuditEvent[]> {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== "") {
      search.set(key, String(value));
    }
  }
  const query = search.size > 0 ? `?${search.toString()}` : "";
  return requestJson<AdminAuditEvent[]>(`/api/v1/admin/audit-events${query}`, {
    headers: { Authorization: `Bearer ${accessToken}` },
  });
}

export function getMyAdminPermissions(
  accessToken: string,
  signal?: AbortSignal,
): Promise<AdminPermission[]> {
  return requestJson<AdminPermission[]>("/api/v1/admin/me/permissions", {
    signal,
    headers: { Authorization: `Bearer ${accessToken}` },
  });
}

export function getAdminUsers(
  accessToken: string,
  filters: {
    query?: string;
    role?: "tenant" | "landlord" | "admin";
    restricted?: boolean;
    limit?: number;
    offset?: number;
  } = {},
): Promise<AdminUserRecord[]> {
  const search = new URLSearchParams();
  if (filters.query) search.set("query", filters.query);
  if (filters.role) search.set("role", filters.role);
  if (filters.restricted !== undefined) {
    search.set("restricted", String(filters.restricted));
  }
  if (filters.limit !== undefined) search.set("limit", String(filters.limit));
  if (filters.offset !== undefined) {
    search.set("offset", String(filters.offset));
  }
  const query = search.size > 0 ? `?${search.toString()}` : "";
  return requestJson<AdminUserRecord[]>(`/api/v1/admin/users${query}`, {
    headers: { Authorization: `Bearer ${accessToken}` },
  });
}

export function getAdminVacancies(
  accessToken: string,
  filters: {
    query?: string;
    status?: VacancyStatus;
    limit?: number;
    offset?: number;
  } = {},
): Promise<AdminVacancyRecord[]> {
  const search = new URLSearchParams();
  if (filters.query) search.set("query", filters.query);
  if (filters.status) search.set("status", filters.status);
  if (filters.limit !== undefined) search.set("limit", String(filters.limit));
  if (filters.offset !== undefined) {
    search.set("offset", String(filters.offset));
  }
  const query = search.size > 0 ? `?${search.toString()}` : "";
  return requestJson<AdminVacancyRecord[]>(`/api/v1/admin/vacancies${query}`, {
    headers: { Authorization: `Bearer ${accessToken}` },
  });
}

export function getAdminVacancyEvents(
  accessToken: string,
  vacancyId: number,
): Promise<VacancyLifecycleEvent[]> {
  return requestJson<VacancyLifecycleEvent[]>(
    `/api/v1/admin/vacancies/${vacancyId}/events`,
    { headers: { Authorization: `Bearer ${accessToken}` } },
  );
}

export function getPublishedListings(accessToken: string, signal?: AbortSignal): Promise<Listing[]> {
  return requestJson<Listing[]>("/api/v1/admin/listings/published", {
    signal,
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
}

export function getRemovedListings(accessToken: string, signal?: AbortSignal): Promise<Listing[]> {
  return requestJson<Listing[]>("/api/v1/admin/listings/removed", {
    signal,
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
}

export function getListingModerationHistory(
  accessToken: string,
  listingId: number,
): Promise<ListingModerationRecord[]> {
  return requestJson<ListingModerationRecord[]>(
    `/api/v1/admin/listings/${listingId}/moderation-history`,
    {
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function approveListing(
  accessToken: string,
  listingId: number,
  reason?: string,
): Promise<Listing> {
  return requestJson<Listing>(
    `/api/v1/admin/listings/${listingId}/approve`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ reason }),
    },
  );
}

export function rejectListing(
  accessToken: string,
  listingId: number,
  reason: string,
): Promise<Listing> {
  return requestJson<Listing>(
    `/api/v1/admin/listings/${listingId}/reject`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ reason }),
    },
  );
}

export function hideListing(
  accessToken: string,
  listingId: number,
  reason: string,
): Promise<Listing> {
  return requestJson<Listing>(
    `/api/v1/admin/listings/${listingId}/hide`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ reason }),
    },
  );
}

export function requestListingCorrections(
  accessToken: string,
  listingId: number,
  reason: string,
): Promise<Listing> {
  return requestJson<Listing>(
    `/api/v1/admin/listings/${listingId}/request-corrections`,
    {
      method: "POST",
      headers: { Authorization: `Bearer ${accessToken}` },
      body: JSON.stringify({ reason }),
    },
  );
}

export function restoreListing(
  accessToken: string,
  listingId: number,
  reason: string,
): Promise<Listing> {
  return requestJson<Listing>(
    `/api/v1/admin/listings/${listingId}/restore`,
    {
      method: "POST",
      headers: { Authorization: `Bearer ${accessToken}` },
      body: JSON.stringify({ reason }),
    },
  );
}

export function submitReport(
  accessToken: string,
  payload: ReportCreateRequest,
): Promise<ReportResponse> {
  return requestJson<ReportResponse>("/api/v1/reports", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
    body: JSON.stringify(payload),
  });
}

export function getMyReports(
  accessToken: string,
): Promise<ReportResponse[]> {
  return requestJson<ReportResponse[]>("/api/v1/users/me/reports", {
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
}

export function getAdminReports(
  accessToken: string,
  statusFilter?: ReportStatus,
  filters: {
    reason?: ReportReason;
    priority?: ReportPriority;
    query?: string;
  } = {},
): Promise<ReportResponse[]> {
  const search = new URLSearchParams();
  if (statusFilter) search.set("status", statusFilter);
  if (filters.reason) search.set("reason", filters.reason);
  if (filters.priority) search.set("priority", filters.priority);
  if (filters.query?.trim()) search.set("query", filters.query.trim());
  const queryString = search.toString();
  const query = queryString ? `?${queryString}` : "";
  return requestJson<ReportResponse[]>(`/api/v1/admin/reports${query}`, {
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
}

export function getReportHistory(
  accessToken: string,
  reportId: number,
): Promise<ReportHistoryRecord[]> {
  return requestJson<ReportHistoryRecord[]>(
    `/api/v1/admin/reports/${reportId}/history`,
    {
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function addReportNote(
  accessToken: string,
  reportId: number,
  note: string,
): Promise<ReportResponse> {
  return requestJson<ReportResponse>(
    `/api/v1/admin/reports/${reportId}/notes`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ note }),
    },
  );
}

export function getMyTrustVerifications(
  accessToken: string,
): Promise<TrustVerificationRequest[]> {
  return requestJson<TrustVerificationRequest[]>(
    "/api/v1/users/me/trust-verifications",
    {
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function getAccountPhoneVerificationStatus(
  accessToken: string,
): Promise<AccountPhoneVerificationStatus> {
  return requestJson<AccountPhoneVerificationStatus>(
    "/api/v1/users/me/phone-verification",
    {
      headers: { Authorization: `Bearer ${accessToken}` },
    },
  );
}

export function submitTrustVerification(
  accessToken: string,
  payload: TrustVerificationSubmission,
): Promise<TrustVerificationRequest> {
  return requestJson<TrustVerificationRequest>(
    "/api/v1/users/me/trust-verifications",
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify(payload),
    },
  );
}

export function uploadTrustVerificationEvidence(
  accessToken: string,
  requestId: number,
  document: File,
): Promise<TrustVerificationEvidence> {
  const formData = new FormData();
  formData.append("document", document);
  return requestJson<TrustVerificationEvidence>(
    `/api/v1/users/me/trust-verifications/${requestId}/evidence`,
    {
      method: "POST",
      headers: { Authorization: `Bearer ${accessToken}` },
      body: formData,
    },
  );
}

export function resubmitTrustVerification(
  accessToken: string,
  requestId: number,
  evidenceStatement: string,
): Promise<TrustVerificationRequest> {
  return requestJson<TrustVerificationRequest>(
    `/api/v1/users/me/trust-verifications/${requestId}/resubmit`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ evidence_statement: evidenceStatement }),
    },
  );
}

export function getAdminTrustVerifications(
  accessToken: string,
  statusFilter?: TrustVerificationStatus,
): Promise<AdminTrustVerificationRequest[]> {
  const query = statusFilter
    ? `?${new URLSearchParams({ status: statusFilter })}`
    : "";
  return requestJson<AdminTrustVerificationRequest[]>(
    `/api/v1/admin/trust-verifications${query}`,
    {
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function decideTrustVerification(
  accessToken: string,
  requestId: number,
  action: "approve" | "reject" | "request_information",
  reason?: string,
): Promise<AdminTrustVerificationRequest> {
  return requestJson<AdminTrustVerificationRequest>(
    `/api/v1/admin/trust-verifications/${requestId}/decision`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ action, reason }),
    },
  );
}

export function getTrustVerificationHistory(
  accessToken: string,
  requestId: number,
): Promise<TrustVerificationHistoryRecord[]> {
  return requestJson<TrustVerificationHistoryRecord[]>(
    `/api/v1/admin/trust-verifications/${requestId}/history`,
    {
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function getAdminTrustVerificationEvidence(
  accessToken: string,
  requestId: number,
): Promise<TrustVerificationEvidence[]> {
  return requestJson<TrustVerificationEvidence[]>(
    `/api/v1/admin/trust-verifications/${requestId}/evidence`,
    {
      headers: { Authorization: `Bearer ${accessToken}` },
    },
  );
}

export async function downloadAdminTrustVerificationEvidence(
  accessToken: string,
  requestId: number,
  evidenceId: number,
): Promise<Blob> {
  const response = await fetch(
    buildApiUrl(
      `/api/v1/admin/trust-verifications/${requestId}/evidence/${evidenceId}`,
    ),
    { headers: { Authorization: `Bearer ${accessToken}` } },
  );
  if (!response.ok) {
    const contentType = response.headers.get("content-type") ?? "";
    const body: unknown = contentType.includes("application/json")
      ? await response.json()
      : await response.text();
    throw new ApiError(
      getErrorMessage(body, response.status),
      response.status,
      getErrorCode(body),
    );
  }
  return response.blob();
}

export function getListingTrustSummary(
  listingId: number,
  signal?: AbortSignal,
): Promise<ListingTrustSummary> {
  return requestJson<ListingTrustSummary>(
    `/api/v1/listings/${listingId}/trust`, { signal },
  );
}

export function assignReportToSelf(
  accessToken: string,
  reportId: number,
): Promise<ReportResponse> {
  return requestJson<ReportResponse>(
    `/api/v1/admin/reports/${reportId}/assign`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );
}

export function resolveReport(
  accessToken: string,
  reportId: number,
  payload: ReportResolutionRequest,
): Promise<ReportResponse> {
  return requestJson<ReportResponse>(
    `/api/v1/admin/reports/${reportId}/resolve`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify(payload),
    },
  );
}

export function dismissReport(
  accessToken: string,
  reportId: number,
  payload: ReportResolutionRequest,
): Promise<ReportResponse> {
  return requestJson<ReportResponse>(
    `/api/v1/admin/reports/${reportId}/dismiss`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify(payload),
    },
  );
}

export function setReportPriority(
  accessToken: string,
  reportId: number,
  priority: ReportPriority,
  reason: string,
): Promise<ReportResponse> {
  return requestJson<ReportResponse>(
    `/api/v1/admin/reports/${reportId}/priority`,
    {
      method: "PATCH",
      headers: { Authorization: `Bearer ${accessToken}` },
      body: JSON.stringify({ priority, reason }),
    },
  );
}

export function escalateReport(
  accessToken: string,
  reportId: number,
  note: string,
): Promise<ReportResponse> {
  return requestJson<ReportResponse>(
    `/api/v1/admin/reports/${reportId}/escalate`,
    {
      method: "POST",
      headers: { Authorization: `Bearer ${accessToken}` },
      body: JSON.stringify({ note }),
    },
  );
}

export function restrictAccount(
  accessToken: string,
  userId: number,
  reason: string,
): Promise<AccountModerationResult> {
  return requestJson<AccountModerationResult>(
    `/api/v1/admin/users/${userId}/restrict`,
    {
      method: "POST",
      headers: { Authorization: `Bearer ${accessToken}` },
      body: JSON.stringify({ reason }),
    },
  );
}

export function restoreAccount(
  accessToken: string,
  userId: number,
  reason: string,
): Promise<AccountModerationResult> {
  return requestJson<AccountModerationResult>(
    `/api/v1/admin/users/${userId}/restore`,
    {
      method: "POST",
      headers: { Authorization: `Bearer ${accessToken}` },
      body: JSON.stringify({ reason }),
    },
  );
}

export function getAccountModerationHistory(
  accessToken: string,
  userId: number,
): Promise<AccountModerationHistoryRecord[]> {
  return requestJson<AccountModerationHistoryRecord[]>(
    `/api/v1/admin/users/${userId}/moderation-history`,
    { headers: { Authorization: `Bearer ${accessToken}` } },
  );
}

export function getAdminRoleHistory(
  accessToken: string,
  userId: number,
): Promise<AdminRoleAssignmentHistoryRecord[]> {
  return requestJson<AdminRoleAssignmentHistoryRecord[]>(
    `/api/v1/admin/users/${userId}/role-history`,
    { headers: { Authorization: `Bearer ${accessToken}` } },
  );
}

export function grantLandlordRole(
  accessToken: string,
  userId: number,
  reason: string,
): Promise<{ user_id: number; role: "landlord"; granted: boolean }> {
  return requestJson<{ user_id: number; role: "landlord"; granted: boolean }>(
    `/api/v1/admin/users/${userId}/roles/landlord`,
    {
      method: "POST",
      headers: { Authorization: `Bearer ${accessToken}` },
      body: JSON.stringify({ reason }),
    },
  );
}

export function getAdminPermissionCatalog(
  accessToken: string,
): Promise<AdminPermission[]> {
  return requestJson<AdminPermission[]>("/api/v1/admin/permissions/catalog", {
    headers: { Authorization: `Bearer ${accessToken}` },
  });
}

export function getAdminUserPermissions(
  accessToken: string,
  userId: number,
): Promise<AdminPermission[]> {
  return requestJson<{ user_id: number; permissions: AdminPermission[] }>(
    `/api/v1/admin/users/${userId}/permissions`,
    { headers: { Authorization: `Bearer ${accessToken}` } },
  ).then((result) => result.permissions);
}

export function getAdminUserPermissionHistory(
  accessToken: string,
  userId: number,
): Promise<AdminPermissionHistoryRecord[]> {
  return requestJson<AdminPermissionHistoryRecord[]>(
    `/api/v1/admin/users/${userId}/permissions/history`,
    { headers: { Authorization: `Bearer ${accessToken}` } },
  );
}

export function changeAdminPermission(
  accessToken: string,
  userId: number,
  permission: AdminPermission,
  reason: string,
  action: "grant" | "revoke",
): Promise<AdminPermission[]> {
  return requestJson<{ user_id: number; permissions: AdminPermission[] }>(
    `/api/v1/admin/users/${userId}/permissions/${action}`,
    {
      method: "POST",
      headers: { Authorization: `Bearer ${accessToken}` },
      body: JSON.stringify({ permission, reason }),
    },
  ).then((result) => result.permissions);
}

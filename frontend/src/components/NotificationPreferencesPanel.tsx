import { useEffect, useState, type FormEvent } from "react";

import {
  getMyNotificationPreferences,
  updateMyNotificationPreference,
  updateMyNotificationSchedule,
  type NotificationDeliverySchedule,
  type NotificationPreferenceCategory,
  type NotificationPreferenceChannel,
  type NotificationPreferences,
  type NotificationPreferenceSetting,
} from "../api";
import AppLink from "./AppLink";
import "./NotificationPreferencesPanel.css";

const categoryDetails: Record<
  NotificationPreferenceCategory,
  { title: string; description: string }
> = {
  vacancy_match: {
    title: "New vacancy and relevant match alerts",
    description:
      "Open or updated vacancies that match a Ready-to-Move rental profile.",
  },
  saved_search: {
    title: "Saved-search alerts",
    description:
      "Rooms matching a saved search. The alert must also be enabled on that saved search.",
  },
  enquiry_updates: {
    title: "Enquiry updates",
    description: "Changes to enquiries you are involved in.",
  },
  viewing_updates: {
    title: "Viewing updates",
    description: "Changes to viewing and rental lead stages you are involved in.",
  },
  rental_interest_updates: {
    title: "Future rental-interest updates",
    description:
      "Registrations, status changes, and withdrawals for future-interest opportunities.",
  },
};

const tenantCategories = Object.keys(
  categoryDetails,
) as NotificationPreferenceCategory[];
const channels: NotificationPreferenceChannel[] = ["in_app", "whatsapp"];

function settingFor(
  preferences: NotificationPreferences,
  category: NotificationPreferenceCategory,
  channel: NotificationPreferenceChannel,
): NotificationPreferenceSetting | undefined {
  return preferences.settings.find(
    (setting) =>
      setting.event_category === category && setting.channel === channel,
  );
}

function errorMessage(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "Notification preferences could not be updated.";
}

export default function NotificationPreferencesPanel({
  accessToken,
  onNavigate,
  audience,
}: {
  accessToken: string;
  onNavigate: (path: string) => void;
  audience: "tenant" | "landlord";
}) {
  const [preferences, setPreferences] = useState<NotificationPreferences | null>(
    null,
  );
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [updating, setUpdating] = useState<string | null>(null);
  const [reloadVersion, setReloadVersion] = useState(0);
  const [scheduleDraft, setScheduleDraft] =
    useState<NotificationDeliverySchedule | null>(null);
  const [isSavingSchedule, setIsSavingSchedule] = useState(false);
  const categories: NotificationPreferenceCategory[] =
    audience === "tenant"
      ? tenantCategories
      : [
          "vacancy_match",
          "enquiry_updates",
          "viewing_updates",
          "rental_interest_updates",
        ];

  useEffect(() => {
    let isCurrent = true;
    setIsLoading(true);
    setLoadError(null);
    void getMyNotificationPreferences(accessToken)
      .then((result) => {
        if (isCurrent) {
          setPreferences(result);
          setScheduleDraft({
            ...result.delivery_schedule,
            quiet_hours_start:
              result.delivery_schedule.quiet_hours_start?.slice(0, 5) ??
              "22:00",
            quiet_hours_end:
              result.delivery_schedule.quiet_hours_end?.slice(0, 5) ??
              "08:00",
          });
        }
      })
      .catch((error: unknown) => {
        if (isCurrent) {
          setLoadError(errorMessage(error));
        }
      })
      .finally(() => {
        if (isCurrent) {
          setIsLoading(false);
        }
      });
    return () => {
      isCurrent = false;
    };
  }, [accessToken, reloadVersion]);

  async function updatePreference(
    category: NotificationPreferenceCategory,
    channel: NotificationPreferenceChannel,
    enabled: boolean,
  ) {
    const key = `${category}:${channel}`;
    setUpdating(key);
    setActionError(null);
    setNotice(null);
    try {
      const updated = await updateMyNotificationPreference(
        accessToken,
        category,
        channel,
        enabled,
      );
      setPreferences(updated);
      setNotice(
        `${categoryDetails[category].title} ${enabled ? "enabled" : "disabled"} for ${channel === "in_app" ? "in-app" : "WhatsApp"} delivery.`,
      );
    } catch (error: unknown) {
      setActionError(errorMessage(error));
    } finally {
      setUpdating(null);
    }
  }

  async function saveSchedule(
    event: FormEvent<HTMLFormElement>,
  ): Promise<void> {
    event.preventDefault();
    if (scheduleDraft === null) {
      return;
    }
    setIsSavingSchedule(true);
    setActionError(null);
    setNotice(null);
    try {
      const updated = await updateMyNotificationSchedule(
        accessToken,
        scheduleDraft,
      );
      setPreferences(updated);
      setScheduleDraft({
        ...updated.delivery_schedule,
        quiet_hours_start:
          updated.delivery_schedule.quiet_hours_start?.slice(0, 5) ??
          scheduleDraft.quiet_hours_start,
        quiet_hours_end:
          updated.delivery_schedule.quiet_hours_end?.slice(0, 5) ??
          scheduleDraft.quiet_hours_end,
      });
      setNotice("Notification delivery schedule saved.");
    } catch (error: unknown) {
      setActionError(errorMessage(error));
    } finally {
      setIsSavingSchedule(false);
    }
  }

  return (
    <section
      aria-labelledby="notification-preferences-heading"
      className="notification-preferences-panel"
    >
      <header className="notification-preferences-heading">
        <div>
          <p className="notification-preferences-eyebrow">YOUR CHOICES</p>
          <h2 id="notification-preferences-heading">
            Notification preferences
          </h2>
        </div>
      </header>
      <p className="notification-preferences-intro">
        Choose which platform updates you receive and whether they arrive
        in-app or by WhatsApp. These settings do not change Ready-to-Move
        participation or consent.
      </p>
      {scheduleDraft !== null && (
        <form
          className="notification-delivery-schedule"
          onSubmit={(event) => void saveSchedule(event)}
        >
          <h3>Delivery schedule</h3>
          <p>
            Saved-search alerts can arrive immediately or as a daily digest at
            9:00 AM in your timezone. Other important updates remain immediate
            except during enabled quiet hours.
          </p>
          <label>
            Saved-search alert frequency
            <select
              onChange={(event) => {
                const frequency = event.currentTarget.value;
                if (frequency === "immediate" || frequency === "daily") {
                  setScheduleDraft({
                    ...scheduleDraft,
                    saved_search_frequency: frequency,
                  });
                }
              }}
              value={scheduleDraft.saved_search_frequency}
            >
              <option value="immediate">Immediately</option>
              <option value="daily">Daily digest</option>
            </select>
          </label>
          <label>
            Timezone (IANA)
            <input
              autoComplete="off"
              onChange={(event) =>
                setScheduleDraft({
                  ...scheduleDraft,
                  timezone: event.currentTarget.value,
                })
              }
              placeholder="Africa/Johannesburg"
              value={scheduleDraft.timezone}
            />
          </label>
          <label className="notification-quiet-hours-toggle">
            <input
              checked={scheduleDraft.quiet_hours_enabled}
              onChange={(event) =>
                setScheduleDraft({
                  ...scheduleDraft,
                  quiet_hours_enabled: event.currentTarget.checked,
                })
              }
              type="checkbox"
            />
            Defer notifications during quiet hours
          </label>
          {scheduleDraft.quiet_hours_enabled && (
            <div className="notification-quiet-hours-fields">
              <label>
                Quiet hours start
                <input
                  onChange={(event) =>
                    setScheduleDraft({
                      ...scheduleDraft,
                      quiet_hours_start: event.currentTarget.value,
                    })
                  }
                  required
                  type="time"
                  value={scheduleDraft.quiet_hours_start ?? ""}
                />
              </label>
              <label>
                Quiet hours end
                <input
                  onChange={(event) =>
                    setScheduleDraft({
                      ...scheduleDraft,
                      quiet_hours_end: event.currentTarget.value,
                    })
                  }
                  required
                  type="time"
                  value={scheduleDraft.quiet_hours_end ?? ""}
                />
              </label>
            </div>
          )}
          <button
            className="notification-preferences-save"
            disabled={isSavingSchedule}
            type="submit"
          >
            {isSavingSchedule ? "Saving…" : "Save schedule"}
          </button>
          <p>Email delivery is not currently supported.</p>
        </form>
      )}

      {loadError !== null && (
        <div className="message message-error" role="alert">
          <p>{loadError}</p>
          <button
            className="notification-preferences-retry"
            onClick={() => setReloadVersion((version) => version + 1)}
            type="button"
          >
            Retry
          </button>
        </div>
      )}
      {actionError !== null && (
        <p className="message message-error" role="alert">
          {actionError}
        </p>
      )}
      {notice !== null && (
        <p className="message message-success" role="status">
          {notice}
        </p>
      )}

      {isLoading ? (
        <p className="notification-preferences-status" role="status">
          Loading notification settings…
        </p>
      ) : preferences !== null ? (
        <div className="notification-preferences-list">
          <div
            aria-hidden="true"
            className="notification-preferences-column-headings"
          >
            <span>Notification type</span>
            <span>In-app</span>
            <span>WhatsApp</span>
          </div>
          {categories.map((category) => (
            <div className="notification-preference-row" key={category}>
              <div className="notification-preference-description">
                <h3>{categoryDetails[category].title}</h3>
                <p>{categoryDetails[category].description}</p>
              </div>
              {channels.map((channel) => {
                const setting = settingFor(preferences, category, channel);
                if (setting === undefined || !setting.supported) {
                  return (
                    <span
                      className="notification-preference-unavailable"
                      key={channel}
                    >
                      <span className="notification-preference-mobile-label">
                        {channel === "in_app" ? "In-app" : "WhatsApp"}
                      </span>
                      Not available
                    </span>
                  );
                }
                return (
                  <label
                    className="notification-preference-toggle"
                    key={channel}
                  >
                    <span className="notification-preference-mobile-label">
                      {channel === "in_app" ? "In-app" : "WhatsApp"}
                    </span>
                    <input
                      aria-label={`${categoryDetails[category].title}, ${channel === "in_app" ? "in-app" : "WhatsApp"}`}
                      checked={setting.enabled}
                      disabled={
                        updating !== null ||
                        (!setting.available && !setting.enabled)
                      }
                      onChange={(event) =>
                        void updatePreference(
                          category,
                          channel,
                          event.currentTarget.checked,
                        )
                      }
                      type="checkbox"
                    />
                  </label>
                );
              })}
            </div>
          ))}
        </div>
      ) : null}

      <p className="notification-preferences-whatsapp-help">
        WhatsApp notifications require a verified number and current opt-in.
        Saved-search alerts also require opting in on each saved search.
        Conversation messaging is managed separately.{" "}
        <AppLink
          href="/conversations?view=settings"
          onNavigate={onNavigate}
        >
          Manage WhatsApp relay settings
        </AppLink>
      </p>
      <p className="notification-preferences-consent-note">
        Turning off a channel withdraws notification consent for that category
        only; it does not pause or withdraw Ready-to-Move participation.
      </p>
    </section>
  );
}

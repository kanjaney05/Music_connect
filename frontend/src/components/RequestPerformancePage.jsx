import { useEffect, useMemo, useState } from 'react'

import { formatPerformanceDateTime } from './formatPerformanceDateTime'
import { instrumentOptions } from './instruments'

export default function RequestPerformancePage({
  requestForm,
  setRequestForm,
  eventTypes,
  musicians,
  performanceRequests,
  selectedMusician,
  availabilityCalendar,
  availabilityMessage,
  isLoadingAvailability,
  onSubmit,
  onDeleteRequest,
  deletingRequestId,
  onAcceptRequest,
  acceptingRequestId,
  serviceProfiles = [],
  selectedServiceProfileId = '',
  currentUser,
}) {
  const [selectedDate, setSelectedDate] = useState('')
  const [acceptanceProfileIds, setAcceptanceProfileIds] = useState({})
  const isProviderView = currentUser?.role === 'SERV-PROVIDER'

  const calendarDays = availabilityCalendar?.days || []
  const hasAvailableProviderSlots =
    String(availabilityCalendar?.provider_id || '') === String(requestForm.musician_id) &&
    calendarDays.some((day) => Array.isArray(day.slots) && day.slots.length > 0)
  const cannotSubmitUnavailableProvider =
    Boolean(requestForm.musician_id) && (isLoadingAvailability || !hasAvailableProviderSlots)

  useEffect(() => {
    const firstAvailableDay = calendarDays.find((day) => Array.isArray(day.slots) && day.slots.length > 0)
    setSelectedDate(firstAvailableDay?.date || calendarDays[0]?.date || '')
  }, [availabilityCalendar, requestForm.musician_id])

  const selectedDayData = useMemo(
    () => calendarDays.find((day) => day.date === selectedDate),
    [calendarDays, selectedDate],
  )

  function formatDayLabel(day) {
    return new Date(`${day}T12:00:00`).toLocaleDateString(undefined, {
      weekday: 'short',
      month: 'short',
      day: 'numeric',
    })
  }

  function formatTimeLabel(isoDateTime) {
    return new Date(isoDateTime).toLocaleTimeString([], {
      hour: 'numeric',
      minute: '2-digit',
    })
  }

  function toDateTimeInputValue(isoDateTime) {
    return isoDateTime.slice(0, 16)
  }

  const requestsForProfiles = performanceRequests.filter((request) => request.musician_id)
  const openRequests = performanceRequests.filter((request) => !request.musician_id)

  function renderRequests(requests, emptyMessage, statusLabel, canAccept = false) {
    if (requests.length === 0) {
      return <article className="loading-state public-empty-state">{emptyMessage}</article>
    }

    return requests.map((performanceRequest) => {
      const musicianLabel = musicians.find(
        (musician) => String(musician.id) === String(performanceRequest.musician_id),
      )
      const eventLabel =
        performanceRequest.event_type === 'Other event' && performanceRequest.other_event
          ? performanceRequest.other_event
          : performanceRequest.event_type
      const eventDateTime = formatPerformanceDateTime(performanceRequest.event_datetime)
      const providerLabel = isProviderView
        ? performanceRequest.musician_id
          ? musicianLabel?.full_name || 'Your service profile'
          : 'Open to local musicians'
        : musicianLabel?.full_name || performanceRequest.provider_name || 'Open musician request'
      const defaultProfileId = serviceProfiles.some(
        (profile) => String(profile.id) === String(selectedServiceProfileId),
      )
        ? String(selectedServiceProfileId)
        : String(serviceProfiles[0]?.id || '')
      const profileId = String(acceptanceProfileIds[performanceRequest.id] ?? defaultProfileId)
      const isAccepting = String(acceptingRequestId) === String(performanceRequest.id)

      return (
        <article className="event-card" key={performanceRequest.id}>
          <div className="event-topline">
            <h3>{eventLabel}</h3>
            <span className="status-pill">{performanceRequest.accepted_at ? 'Accepted' : statusLabel}</span>
          </div>
          <p>{providerLabel}</p>
          {performanceRequest.preferred_instrument ? <p>Preferred instrument: {performanceRequest.preferred_instrument}</p> : null}
          <div className="event-date-time">
            <p><strong>Date:</strong> {eventDateTime.date}</p>
            <p><strong>Time:</strong> {eventDateTime.time}</p>
          </div>
          {performanceRequest.notes ? <p>{performanceRequest.notes}</p> : null}
          {canAccept && !performanceRequest.accepted_at ? (
            <div className="profile-selector-actions">
              <label>
                Accept as
                <select
                  aria-label={`Service profile for ${eventLabel}`}
                  value={profileId}
                  disabled={isAccepting}
                  onChange={(event) =>
                    setAcceptanceProfileIds((current) => ({
                      ...current,
                      [performanceRequest.id]: event.target.value,
                    }))
                  }
                >
                  <option value="">Select a service profile</option>
                  {serviceProfiles.map((profile) => (
                    <option key={profile.id} value={profile.id}>
                      {profile.full_name} · {profile.instrument}
                    </option>
                  ))}
                </select>
              </label>
              <button
                className="button primary slim-button"
                type="button"
                disabled={!profileId || isAccepting}
                onClick={() => onAcceptRequest?.(performanceRequest, Number(profileId))}
              >
                {isAccepting ? 'Accepting…' : 'Accept request'}
              </button>
            </div>
          ) : null}
          {currentUser?.role === 'CONSUMER' ? (
            <button
              className="chip danger"
              type="button"
              disabled={String(deletingRequestId) === String(performanceRequest.id)}
              onClick={() => onDeleteRequest?.(performanceRequest)}
            >
              {String(deletingRequestId) === String(performanceRequest.id) ? 'Cancelling…' : 'Cancel request'}
            </button>
          ) : null}
        </article>
      )
    })
  }

  return (
    <section className="content-grid events-grid route-page">
      <article className="card form-card request-card full-span-card">
        <div className="section-head">
          <p className="eyebrow">{isProviderView ? 'Provider dashboard' : 'Performance request'}</p>
          <h2>{isProviderView ? 'Performance requests' : 'Request a musician for an event'}</h2>
        </div>

        {isProviderView ? (
          <p className="hero-text">
            Review requests for your service profiles and open requests available to local musicians.
          </p>
        ) : <form className="stack-form" onSubmit={onSubmit}>
          <div className="field-grid">
            <label>
              Event type
              <select
                value={requestForm.event_type}
                onChange={(event) => setRequestForm({ ...requestForm, event_type: event.target.value })}
                required
              >
                {eventTypes.map((eventType) => (
                  <option key={eventType} value={eventType}>
                    {eventType}
                  </option>
                ))}
              </select>
            </label>

            <label>
              Preferred musician (optional)
              <select
                value={requestForm.musician_id}
                onChange={(event) => {
                  const musicianId = event.target.value
                  const musician = musicians.find((item) => String(item.id) === musicianId)
                  setRequestForm((current) => ({
                    ...current,
                    musician_id: musicianId,
                    event_datetime: '',
                    preferred_instrument: musician?.instrument || '',
                    preferred_other_instrument: '',
                  }))
                }}
              >
                <option value="">No preference</option>
                {musicians.map((musician) => (
                  <option key={musician.id} value={musician.id}>
                    {musician.full_name} - {musician.instrument} ({musician.city}, {musician.state}
                    {musician.zip_code ? ` · ${musician.zip_code}` : ''})
                  </option>
                ))}
              </select>
            </label>
            <label>
              Preferred instrument
              <select
                value={requestForm.preferred_instrument}
                onChange={(event) => setRequestForm({ ...requestForm, preferred_instrument: event.target.value })}
              >
                <option value="">No preference</option>
                {requestForm.preferred_instrument && !instrumentOptions.includes(requestForm.preferred_instrument) ? (
                  <option value={requestForm.preferred_instrument}>{requestForm.preferred_instrument}</option>
                ) : null}
                {instrumentOptions.map((instrument) => (
                  <option key={instrument} value={instrument}>
                    {instrument}
                  </option>
                ))}
              </select>
            </label>
          </div>

          {requestForm.preferred_instrument === 'Other' ? (
            <label>
              Preferred instrument name
              <input
                value={requestForm.preferred_other_instrument}
                onChange={(event) => setRequestForm({ ...requestForm, preferred_other_instrument: event.target.value })}
                placeholder="Enter the instrument name"
                required
              />
            </label>
          ) : null}

          {requestForm.event_type === 'Other event' ? (
            <label>
              Other event
              <input
                value={requestForm.other_event}
                onChange={(event) => setRequestForm({ ...requestForm, other_event: event.target.value })}
                placeholder="Describe the event type"
                required
              />
            </label>
          ) : null}

          <div className="field-grid">
            {!requestForm.musician_id ? (
              <label>
                Event date and time
                <input
                  type="datetime-local"
                  value={requestForm.event_datetime}
                  onChange={(event) => setRequestForm({ ...requestForm, event_datetime: event.target.value })}
                  required
                />
              </label>
            ) : null}
            <label>
              Notes
              <input
                value={requestForm.notes}
                onChange={(event) => setRequestForm({ ...requestForm, notes: event.target.value })}
                placeholder="Anything the musician should know"
              />
            </label>
          </div>

          <div className="availability-picker">
            <div className="section-head compact">
              <p className="eyebrow">Availability</p>
              <h2>Choose a day, then choose a time slot</h2>
            </div>
            <p className="role-chip-inline">Time zone: {availabilityCalendar?.timezone_label || 'Local time'}</p>

            {availabilityMessage ? <p className="role-chip-inline">{availabilityMessage}</p> : null}

            <div className="availability-day-grid">
              {calendarDays.map((day) => {
                const slotCount = Array.isArray(day.slots) ? day.slots.length : 0
                const isSelected = selectedDate === day.date

                return (
                  <button
                    type="button"
                    key={day.date}
                    className={`chip availability-day-chip ${isSelected ? 'active' : ''}`}
                    onClick={() => setSelectedDate(day.date)}
                  >
                    <span>{formatDayLabel(day.date)}</span>
                    <small>{slotCount} slot(s)</small>
                  </button>
                )
              })}
            </div>

            <div className="availability-slot-group">
              {isLoadingAvailability ? (
                <article className="loading-state public-empty-state">Loading slots…</article>
              ) : selectedDayData && selectedDayData.slots.length > 0 ? (
                <div className="availability-slot-buttons">
                  {selectedDayData.slots.map((slot) => {
                    const slotValue = toDateTimeInputValue(slot.starts_at)
                    const isActive = requestForm.event_datetime === slotValue
                    return (
                      <button
                        className={`button ${isActive ? 'primary' : 'secondary'} slim-button`}
                        type="button"
                        key={slot.id}
                        onClick={() => setRequestForm({ ...requestForm, event_datetime: slotValue })}
                      >
                        {formatTimeLabel(slot.starts_at)} to {formatTimeLabel(slot.ends_at)}
                      </button>
                    )
                  })}
                </div>
              ) : (
                <article className="loading-state public-empty-state">No slots published for this day.</article>
              )}
            </div>
          </div>

          <button className="button primary" type="submit" disabled={cannotSubmitUnavailableProvider}>
            Submit request
          </button>
        </form>}

        {!isProviderView && selectedMusician ? (
          <div className="spotlight request-spotlight">
            <span>Selected musician</span>
            <h2>{selectedMusician.full_name}</h2>
            <p>
              {selectedMusician.instrument} in {selectedMusician.city}, {selectedMusician.state}
              {selectedMusician.zip_code ? ` · ${selectedMusician.zip_code}` : ''}
            </p>
            <p>Preferred event: {selectedMusician.preferred_event_type || 'Any event'}</p>
            <p>Prefers requests by {selectedMusician.preferred_contact_method === 'phone' ? 'phone' : 'email'}</p>
          </div>
        ) : null}
      </article>

      {isProviderView ? (
        <>
          <article className="card list-card request-summary-card full-span-card">
            <div className="section-head compact">
              <p className="eyebrow">Assigned requests</p>
              <h2>Requests for your service profiles</h2>
            </div>
            <div className="card-list">
              {renderRequests(requestsForProfiles, 'No requests have been made for your service profiles.', 'For your profile')}
            </div>
          </article>

          <article className="card list-card request-summary-card full-span-card">
            <div className="section-head compact">
              <p className="eyebrow">Open requests</p>
              <h2>Open requests for local musicians</h2>
            </div>
            <div className="card-list">
              {renderRequests(openRequests, 'There are no open requests for local musicians.', 'Open request', true)}
            </div>
          </article>
        </>
      ) : (
        <article className="card list-card request-summary-card full-span-card">
          <div className="section-head compact">
            <p className="eyebrow">Recent requests</p>
            <h2>Submitted performance requests</h2>
          </div>
          <div className="card-list">
            {renderRequests(performanceRequests, 'You have no submitted performance requests.', 'Requested')}
          </div>
        </article>
      )}
    </section>
  )
}

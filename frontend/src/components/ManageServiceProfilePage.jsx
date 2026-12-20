import { useMemo, useState } from 'react'

import { instrumentOptions } from './instruments'

export default function ManageServiceProfilePage({
  profileForm,
  setProfileForm,
  onSubmit,
  currentUser,
  isSaving,
  isSavingAvailability,
  hasProfile,
  message,
  availabilityMessage,
  availabilityCalendar,
  preferredEventTypes = [],
  canManageAvailability = false,
  serviceProfiles = [],
  performanceRequests = [],
  publicServiceProviders = [],
  selectedServiceProfileId = '',
  onSelectServiceProfile,
  onCreateNewProfile,
  onDeleteServiceProfile,
  onCreateAvailabilitySlot,
  onUpdateAvailabilitySlot,
  onDeleteAvailabilitySlot,
  onDownloadPerformanceCalendar,
  formatProviderLocation,
}) {
  const [slotForm, setSlotForm] = useState({
    date: '',
    start_time: '',
    end_time: '',
  })
  const [slotFormMessage, setSlotFormMessage] = useState('')
  const [editingSlot, setEditingSlot] = useState(null)

  const daysWithSlots = useMemo(
    () => (availabilityCalendar?.days || []).filter((day) => Array.isArray(day.slots) && day.slots.length > 0),
    [availabilityCalendar],
  )

  const slotCount = useMemo(
    () => daysWithSlots.reduce((total, day) => total + day.slots.length, 0),
    [daysWithSlots],
  )

  const selectedProfile = useMemo(
    () => serviceProfiles.find((profile) => String(profile.id) === String(selectedServiceProfileId)) || null,
    [serviceProfiles, selectedServiceProfileId],
  )

  const profileStats = useMemo(
    () => serviceProfiles.map((profile) => {
      const profileRequests = performanceRequests.filter(
        (performanceRequest) => String(performanceRequest.musician_id) === String(profile.id),
      )
      const upcomingEvents = profileRequests
        .filter((performanceRequest) => new Date(performanceRequest.event_datetime).getTime() >= Date.now())
        .sort((left, right) => new Date(left.event_datetime) - new Date(right.event_datetime))
      const pastEvents = profileRequests
        .filter((performanceRequest) => new Date(performanceRequest.event_datetime).getTime() < Date.now())
        .sort((left, right) => new Date(right.event_datetime) - new Date(left.event_datetime))
      const publicProfile = publicServiceProviders.find((provider) => String(provider.id) === String(profile.id))

      return {
        profile,
        upcomingEvents,
        pastEvents,
        requestCount: profileRequests.length,
        averageRating: publicProfile?.average_rating || 0,
        ratingCount: publicProfile?.rating_count || 0,
      }
    }),
    [performanceRequests, publicServiceProviders, serviceProfiles],
  )

  function formatEvent(performanceRequest) {
    const eventLabel =
      performanceRequest.event_type === 'Other event' && performanceRequest.other_event
        ? performanceRequest.other_event
        : performanceRequest.event_type
    return `${eventLabel} · ${performanceRequest.event_datetime}`
  }

  function updateBandMember(index, nextMember) {
    const nextMembers = (profileForm.band_members || []).map((member, memberIndex) =>
      memberIndex === index ? nextMember : member,
    )
    setProfileForm({ ...profileForm, band_members: nextMembers })
  }

  function addBandMember() {
    setProfileForm({
      ...profileForm,
      band_members: [
        ...(profileForm.band_members || []),
        {
          full_name: '',
          instrument: 'Piano',
          phone: '',
          email: '',
          bio: '',
          rate: 'Available upon request',
          preferred_event_type: 'Any event',
          preferred_contact_method: 'email',
          available_weekends: true,
          travel_buffer_minutes: 120,
        },
      ],
    })
  }

  function removeBandMember(index) {
    setProfileForm({
      ...profileForm,
      band_members: (profileForm.band_members || []).filter((_, memberIndex) => memberIndex !== index),
    })
  }

  function formatDayLabel(day) {
    return new Date(`${day}T12:00:00`).toLocaleDateString(undefined, {
      weekday: 'short',
      month: 'short',
      day: 'numeric',
    })
  }

  function formatSlotTime(isoDateTime) {
    return new Date(isoDateTime).toLocaleTimeString([], {
      hour: 'numeric',
      minute: '2-digit',
    })
  }

  function toDateTimeParts(isoDateTime) {
    const localDateTime = new Date(isoDateTime)
    const year = localDateTime.getFullYear()
    const month = String(localDateTime.getMonth() + 1).padStart(2, '0')
    const day = String(localDateTime.getDate()).padStart(2, '0')
    const hours = String(localDateTime.getHours()).padStart(2, '0')
    const minutes = String(localDateTime.getMinutes()).padStart(2, '0')
    return {
      date: `${year}-${month}-${day}`,
      time: `${hours}:${minutes}`,
    }
  }

  function beginEditSlot(slot) {
    const start = toDateTimeParts(slot.starts_at)
    const end = toDateTimeParts(slot.ends_at)
    setEditingSlot({
      id: slot.id,
      date: start.date,
      start_time: start.time,
      end_time: end.time,
    })
    setSlotFormMessage('')
  }

  async function saveEditSlot(event) {
    event.preventDefault()
    if (!editingSlot) {
      return
    }

    if (!editingSlot.date || !editingSlot.start_time || !editingSlot.end_time) {
      setSlotFormMessage('Choose a date plus start and end times.')
      return
    }

    const startsAt = `${editingSlot.date}T${editingSlot.start_time}:00`
    const endsAt = `${editingSlot.date}T${editingSlot.end_time}:00`
    const updated = await onUpdateAvailabilitySlot(editingSlot.id, { startsAt, endsAt })
    if (updated) {
      setEditingSlot(null)
    }
  }

  async function handleSlotSubmit(event) {
    event.preventDefault()
    setSlotFormMessage('')

    if (!slotForm.date || !slotForm.start_time || !slotForm.end_time) {
      setSlotFormMessage('Choose a date plus start and end times.')
      return
    }

    const startsAt = `${slotForm.date}T${slotForm.start_time}:00`
    const endsAt = `${slotForm.date}T${slotForm.end_time}:00`
    const created = await onCreateAvailabilitySlot({ startsAt, endsAt })
    if (created) {
      setSlotForm({ date: '', start_time: '', end_time: '' })
    }
  }

  return (
    <section className="content-grid route-page single-column-page">
      {currentUser.role === 'SERV-PROVIDER' ? (
        <article className="card list-card full-span-card profile-stats-card">
          <div className="section-head">
            <p className="eyebrow">Profile dashboard</p>
            <h2>All profile stats</h2>
          </div>
          {profileStats.length > 0 ? (
            <div className="profile-stats-grid">
              {profileStats.map(({ profile, upcomingEvents, pastEvents, requestCount, averageRating, ratingCount }) => (
                <article className="profile-stat-card" key={profile.id}>
                  <div className="profile-head">
                    <h3>{profile.full_name}</h3>
                    <p>{profile.instrument}</p>
                  </div>
                  <div className="profile-stat-metrics">
                    <strong>{ratingCount > 0 ? `${averageRating.toFixed(1)} / 5` : 'No ratings'}</strong>
                    <span>average rating</span>
                    <strong>{requestCount}</strong>
                    <span>service requests</span>
                  </div>
                  <div className="profile-stat-events">
                    <div>
                      <strong>Upcoming events</strong>
                      {upcomingEvents.length > 0 ? (
                        <ul>{upcomingEvents.map((event) => <li key={event.id}>{formatEvent(event)}</li>)}</ul>
                      ) : <span>None scheduled</span>}
                    </div>
                    <div>
                      <strong>Past events</strong>
                      {pastEvents.length > 0 ? (
                        <ul>{pastEvents.map((event) => <li key={event.id}>{formatEvent(event)}</li>)}</ul>
                      ) : <span>None recorded</span>}
                    </div>
                  </div>
                </article>
              ))}
            </div>
          ) : <p className="loading-state">Create a service profile to see profile stats.</p>}
        </article>
      ) : null}
      <article className="card form-card full-span-card profile-editor-card">
        <div className="section-head">
          <p className="eyebrow">My profile</p>
          <h2>{hasProfile ? 'Edit your profile' : 'Create your profile'}</h2>
          <p className="hero-text profile-helper">
            Your profiles are tied to <strong>{currentUser.email}</strong>. You can switch between them, create another one,
            or remove one you no longer need.
          </p>
        </div>

        <div className="profile-selector-row">
          <label>
            Select profile
            <select
              value={selectedServiceProfileId}
              onChange={(event) => onSelectServiceProfile?.(event.target.value)}
            >
              <option value="">Create a new profile</option>
              {serviceProfiles.map((profile) => (
                <option key={profile.id} value={profile.id}>
                  {profile.full_name} - {profile.instrument}
                </option>
              ))}
            </select>
          </label>

          <div className="profile-selector-actions">
            <button className="chip" type="button" onClick={() => onCreateNewProfile?.()}>
              New profile
            </button>
            {selectedProfile ? (
              <button className="chip danger" type="button" onClick={() => onDeleteServiceProfile?.(selectedProfile.id)}>
                Delete profile
              </button>
            ) : null}
          </div>
        </div>

        <form className="stack-form" onSubmit={onSubmit}>
          <div className="field-grid">
            <label>
              Full name
              <input
                value={profileForm.full_name}
                onChange={(event) => setProfileForm({ ...profileForm, full_name: event.target.value })}
                placeholder="Your name"
                required
              />
            </label>
            <label>
              Instrument
              <select
                value={profileForm.instrument}
                onChange={(event) => setProfileForm({ ...profileForm, instrument: event.target.value })}
                required
              >
                {profileForm.instrument && !instrumentOptions.includes(profileForm.instrument) ? (
                  <option value={profileForm.instrument}>{profileForm.instrument}</option>
                ) : null}
                {instrumentOptions.map((instrument) => (
                  <option key={instrument} value={instrument}>
                    {instrument}
                  </option>
                ))}
              </select>
            </label>
          </div>

          {profileForm.instrument === 'Other' ? (
            <label>
              Instrument name
              <input
                value={profileForm.other_instrument}
                onChange={(event) => setProfileForm({ ...profileForm, other_instrument: event.target.value })}
                placeholder="Enter the instrument name"
                required
              />
            </label>
          ) : null}

          <label className="checkbox-row profile-checkbox-row">
            <input
              type="checkbox"
              checked={Boolean(profileForm.is_band)}
              onChange={(event) => setProfileForm({ ...profileForm, is_band: event.target.checked })}
            />
            Register this profile as a band
          </label>

          {profileForm.is_band ? (
            <div className="band-member-editor">
              <label>
                Band name
                <input
                  value={profileForm.band_name || ''}
                  onChange={(event) => setProfileForm({ ...profileForm, band_name: event.target.value })}
                  placeholder="The band name"
                  required
                />
              </label>
              <div className="section-head compact">
                <h3>Band members</h3>
                <p className="role-chip-inline">The leader owns this collective profile. Add each performer and their individual details.</p>
              </div>
              {(profileForm.band_members || []).map((member, index) => (
                <article className="band-member-editor-card" key={`${index}-${member.full_name}`}>
                  <div className="event-topline">
                    <h4>Member {index + 1}</h4>
                    <button className="chip danger" type="button" onClick={() => removeBandMember(index)}>
                      Remove
                    </button>
                  </div>
                  <div className="field-grid">
                    <label>
                      Full name
                      <input value={member.full_name} onChange={(event) => updateBandMember(index, { ...member, full_name: event.target.value })} required />
                    </label>
                    <label>
                      Instrument
                      <select value={member.instrument} onChange={(event) => updateBandMember(index, { ...member, instrument: event.target.value })} required>
                        {instrumentOptions.map((instrument) => <option key={instrument} value={instrument}>{instrument}</option>)}
                      </select>
                    </label>
                  </div>
                  <div className="field-grid">
                    <label>
                      Phone
                      <input value={member.phone} onChange={(event) => updateBandMember(index, { ...member, phone: event.target.value })} required />
                    </label>
                    <label>
                      Email
                      <input type="email" value={member.email} onChange={(event) => updateBandMember(index, { ...member, email: event.target.value })} required />
                    </label>
                  </div>
                  <label>
                    Bio and other information
                    <textarea value={member.bio} onChange={(event) => updateBandMember(index, { ...member, bio: event.target.value })} placeholder="Describe this member's role or experience." />
                  </label>
                  <div className="field-grid">
                    <label>
                      Rate
                      <input value={member.rate} onChange={(event) => updateBandMember(index, { ...member, rate: event.target.value })} />
                    </label>
                    <label>
                      Preferred event type
                      <select value={member.preferred_event_type} onChange={(event) => updateBandMember(index, { ...member, preferred_event_type: event.target.value })}>
                        {preferredEventTypes.map((eventType) => <option key={eventType} value={eventType}>{eventType}</option>)}
                      </select>
                    </label>
                  </div>
                </article>
              ))}
              <button className="button secondary" type="button" onClick={addBandMember}>
                Add band member
              </button>
            </div>
          ) : null}

          <div className="field-grid">
            <label>
              City
              <input
                value={profileForm.city}
                onChange={(event) => setProfileForm({ ...profileForm, city: event.target.value })}
                placeholder="Auto-filled from zip code"
                readOnly
              />
            </label>
            <label>
              State
              <input
                value={profileForm.state}
                onChange={(event) => setProfileForm({ ...profileForm, state: event.target.value })}
                placeholder="Auto-filled from zip code"
                readOnly
              />
            </label>
          </div>

          <div className="field-grid">
            <label>
              Zip code
              <input
                value={profileForm.zip_code || ''}
                onChange={(event) => setProfileForm({ ...profileForm, zip_code: event.target.value })}
                placeholder="12345"
                inputMode="numeric"
                autoComplete="postal-code"
                required
              />
            </label>
            <div className="field-hint location-preview">
              <span>Detected location</span>
              <strong>{typeof formatProviderLocation === 'function' ? formatProviderLocation(profileForm) : 'Add a zip code to preview the city and state.'}</strong>
            </div>
          </div>

          <div className="field-grid">
            <label>
              Phone number
              <input
                value={profileForm.phone}
                onChange={(event) => setProfileForm({ ...profileForm, phone: event.target.value })}
                placeholder="(555) 123-4567"
                required
              />
            </label>
            <label>
              Email
              <input className="profile-email-readonly" value={currentUser.email} readOnly />
            </label>
          </div>

          <label>
            Bio
            <textarea
              value={profileForm.bio}
              onChange={(event) => setProfileForm({ ...profileForm, bio: event.target.value })}
              placeholder="Briefly describe the work you do and the events you take on."
            />
          </label>

          <div className="field-grid">
            <label>
              Rate
              <input
                value={profileForm.rate}
                onChange={(event) => setProfileForm({ ...profileForm, rate: event.target.value })}
                placeholder="Available upon request"
              />
            </label>
            <label className="checkbox-row profile-checkbox-row">
              <input
                type="checkbox"
                checked={profileForm.available_weekends}
                onChange={(event) => setProfileForm({ ...profileForm, available_weekends: event.target.checked })}
              />
              Available on weekends
            </label>
          </div>

          <div className="field-grid">
            <label>
              Preferred event type
              <select
                value={profileForm.preferred_event_type}
                onChange={(event) => setProfileForm({ ...profileForm, preferred_event_type: event.target.value })}
              >
                {preferredEventTypes.map((eventType) => (
                  <option key={eventType} value={eventType}>
                    {eventType}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Preferred request method
              <select
                value={profileForm.preferred_contact_method}
                onChange={(event) => setProfileForm({ ...profileForm, preferred_contact_method: event.target.value })}
              >
                <option value="email">Email</option>
                <option value="phone">Phone</option>
              </select>
            </label>
          </div>

          <label>
            Travel and preparation buffer (minutes)
            <input
              type="number"
              min="0"
              max="720"
              value={profileForm.travel_buffer_minutes}
              onChange={(event) =>
                setProfileForm({
                  ...profileForm,
                  travel_buffer_minutes: Number(event.target.value || 0),
                })
              }
              required
            />
          </label>

          <button className="button primary" type="submit" disabled={isSaving}>
            {isSaving ? 'Saving…' : selectedProfile ? 'Save profile changes' : 'Create profile'}
          </button>
        </form>

        {message ? <p className="message-banner auth-message">{message}</p> : null}

        {canManageAvailability ? (
          <div className="availability-editor">
            <div className="section-head compact">
              <p className="eyebrow">Availability calendar</p>
              <h2>Publish your next 30 days of time slots</h2>
            </div>
            <p className="hero-text availability-helper">
              Customers will see these slots by day in a calendar. Your current minimum gap between bookings is{' '}
              <strong>{profileForm.travel_buffer_minutes} minutes</strong>.
            </p>
            <p className="role-chip-inline">Time zone: {availabilityCalendar?.timezone_label || 'Local time'}</p>

            <form className="stack-form" onSubmit={handleSlotSubmit}>
              <div className="field-grid availability-grid">
                <label>
                  Date
                  <input
                    type="date"
                    value={slotForm.date}
                    onChange={(event) => setSlotForm({ ...slotForm, date: event.target.value })}
                    required
                  />
                </label>
                <label>
                  Start time
                  <input
                    type="time"
                    value={slotForm.start_time}
                    onChange={(event) => setSlotForm({ ...slotForm, start_time: event.target.value })}
                    required
                  />
                </label>
                <label>
                  End time
                  <input
                    type="time"
                    value={slotForm.end_time}
                    onChange={(event) => setSlotForm({ ...slotForm, end_time: event.target.value })}
                    required
                  />
                </label>
              </div>

              <button className="button secondary" type="submit" disabled={isSavingAvailability}>
                {isSavingAvailability ? 'Saving slot…' : 'Add availability slot'}
              </button>
            </form>

            {slotFormMessage ? <p className="message-banner auth-message">{slotFormMessage}</p> : null}
            {availabilityMessage ? <p className="message-banner auth-message">{availabilityMessage}</p> : null}

            <div className="availability-list card-list">
              {daysWithSlots.length > 0 ? (
                daysWithSlots.map((day) => (
                  <article className="card availability-day-card" key={day.date}>
                    <div className="section-head compact availability-day-head">
                      <h3>{formatDayLabel(day.date)}</h3>
                      <span className="status-pill">{day.slots.length} slot(s)</span>
                    </div>
                    <div className="availability-slot-list">
                      {day.slots.map((slot) => {
                        const isEditing = editingSlot?.id === slot.id

                        return (
                          <div className="availability-slot-row" key={slot.id}>
                            {isEditing ? (
                              <form className="availability-edit-form" onSubmit={saveEditSlot}>
                                <input
                                  type="date"
                                  value={editingSlot.date}
                                  onChange={(event) => setEditingSlot({ ...editingSlot, date: event.target.value })}
                                  required
                                />
                                <input
                                  type="time"
                                  value={editingSlot.start_time}
                                  onChange={(event) => setEditingSlot({ ...editingSlot, start_time: event.target.value })}
                                  required
                                />
                                <input
                                  type="time"
                                  value={editingSlot.end_time}
                                  onChange={(event) => setEditingSlot({ ...editingSlot, end_time: event.target.value })}
                                  required
                                />
                                <button className="chip" type="submit" disabled={isSavingAvailability}>
                                  Save
                                </button>
                                <button className="chip" type="button" onClick={() => setEditingSlot(null)} disabled={isSavingAvailability}>
                                  Cancel
                                </button>
                              </form>
                            ) : (
                              <>
                                <p>
                                  {formatSlotTime(slot.starts_at)} to {formatSlotTime(slot.ends_at)}
                                </p>
                                <div className="availability-slot-actions">
                                  {slot.is_reserved ? <span className="status-pill">Reserved</span> : null}
                                  {slot.is_reserved ? (
                                    <button
                                      className="chip"
                                      type="button"
                                      onClick={() => onDownloadPerformanceCalendar?.(slot.id)}
                                      disabled={isSavingAvailability}
                                    >
                                      Add to Google Calendar
                                    </button>
                                  ) : null}
                                  <button
                                    className="chip"
                                    type="button"
                                    onClick={() => beginEditSlot(slot)}
                                    disabled={isSavingAvailability || slot.is_reserved}
                                  >
                                    Edit
                                  </button>
                                  <button
                                    className="chip"
                                    type="button"
                                    onClick={() => onDeleteAvailabilitySlot(slot.id)}
                                    disabled={isSavingAvailability || slot.is_reserved}
                                  >
                                    Remove
                                  </button>
                                </div>
                              </>
                            )}
                          </div>
                        )
                      })}
                    </div>
                  </article>
                ))
              ) : (
                <article className="loading-state public-empty-state">
                  {slotCount === 0 ? 'No slots published yet for the next 30 days.' : 'No slots available.'}
                </article>
              )}
            </div>
          </div>
        ) : null}
      </article>
    </section>
  )
}
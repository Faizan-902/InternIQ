import { useEffect, useState } from 'react';
import { useAppStore } from '../../store/useAppStore';

export function PreferenceFields({ disabled }: { disabled: boolean }) {
  const { profile, updateProfile } = useAppStore();
  const [custom, setCustom] = useState('');
  const [addingCustom, setAddingCustom] = useState(false);
  const [roleText, setRoleText] = useState(profile.rolesPreference.join(', '));
  useEffect(() => setRoleText(profile.rolesPreference.join(', ')), [profile.rolesPreference]);
  const groups = [
    { values: ['SDE Intern', 'AI / ML Intern'], field: 'rolesPreference' },
    { values: ['Bengaluru', 'Remote'], field: 'locationsPreference' },
    { values: ['Python', 'React'], field: 'skillsPreference' },
    { values: profile.customPreferences ?? [], field: 'customPreferences' },
  ] as const;

  const workModes = ['remote', 'hybrid', 'onsite'] as const;

  return (
    <fieldset className="profile-preferences" disabled={disabled}>
      <legend>Career goals, preferences &amp; hard constraints</legend>
      <label className="profile-subsection">
        Target roles (comma-separated)
        <input
          aria-label="Target roles"
          maxLength={600}
          value={roleText}
          onChange={(event) => setRoleText(event.target.value)}
          onBlur={() => updateProfile({ rolesPreference: [...new Set(roleText.split(',').map(role => role.trim().slice(0, 160)).filter(Boolean))].slice(0, 20) })}
          placeholder="e.g. Python Intern, Data Analyst Intern"
        />
      </label>
      <label className="profile-subsection" style={{ marginBottom: 12 }}>
        Natural-language internship goal
        <input
          aria-label="Internship goal"
          maxLength={240}
          value={profile.naturalLanguageGoal ?? ''}
          onChange={(e) => updateProfile({ naturalLanguageGoal: e.target.value })}
          placeholder="e.g. Find remote or Bengaluru Python backend / AI internships for 2027 batch"
        />
      </label>
      <div className="profile-preference-options">
        {groups.flatMap(({ values, field }) =>
          values.map((value) => {
            const active = profile[field] ?? [];
            return (
              <button
                className="pill"
                key={`${field}-${value}`}
                type="button"
                aria-pressed={active.includes(value)}
                onClick={() =>
                  updateProfile({
                    [field]: active.includes(value)
                      ? active.filter((item) => item !== value)
                      : [...active, value],
                  })
                }
              >
                {value}
              </button>
            );
          }),
        )}
        {workModes.map((mode) => {
          const activeModes = profile.workModesPreference ?? ['remote', 'hybrid'];
          const pressed = activeModes.includes(mode);
          return (
            <button
              className="pill"
              key={`mode-${mode}`}
              type="button"
              aria-pressed={pressed}
              onClick={() =>
                updateProfile({
                  workModesPreference: pressed
                    ? activeModes.filter((m) => m !== mode)
                    : [...activeModes, mode],
                })
              }
            >
              Mode: {mode}
            </button>
          );
        })}
        <button className="pill" type="button" onClick={() => setAddingCustom(!addingCustom)}>
          + Add custom
        </button>
      </div>

      {addingCustom && (
        <form
          className="custom-preference"
          style={{ marginTop: 8 }}
          onSubmit={(event) => {
            event.preventDefault();
            const value = custom.trim();
            if (value) {
              updateProfile({
                customPreferences: [...new Set([...(profile.customPreferences ?? []), value])].slice(0, 20),
              });
            }
            setCustom('');
            setAddingCustom(false);
          }}
        >
          <input
            aria-label="Custom preference"
            maxLength={60}
            value={custom}
            onChange={(event) => setCustom(event.target.value)}
            autoFocus
          />
          <button className="pill" type="submit">
            Add
          </button>
        </form>
      )}

      <div className="profile-grid" style={{ marginTop: 12 }}>
        <label>
          Minimum monthly stipend (INR)
          <input
            aria-label="Minimum monthly stipend"
            type="number"
            min={0}
            max={1000000}
            value={profile.minStipend ?? ''}
            onChange={(e) => {
              const raw = e.target.value.trim();
              updateProfile({ minStipend: raw ? Number(raw) : null });
            }}
            placeholder="No minimum"
          />
        </label>
        <label>
          Max application packets per run (1–10)
          <input
            aria-label="Max application packets"
            type="number"
            min={1}
            max={10}
            value={profile.maxPackets ?? 5}
            onChange={(e) => {
              const val = Math.min(10, Math.max(1, Number(e.target.value) || 5));
              updateProfile({ maxPackets: val });
            }}
          />
        </label>
      </div>

      <div className="profile-constraints">
        <label className="inline-check">
          <input
            type="checkbox"
            checked={profile.hardWorkMode === true}
            onChange={(event) => updateProfile({ hardWorkMode: event.target.checked })}
          />
          Require selected work modes (otherwise a preference)
        </label>
        <label className="inline-check">
          <input
            type="checkbox"
            checked={profile.hardMinStipend === true}
            onChange={(event) => updateProfile({ hardMinStipend: event.target.checked })}
          />
          Require the stated minimum stipend (missing stipend needs review)
        </label>
        <label className="inline-check">
          <input
            type="checkbox"
            checked={Boolean(profile.allowUnpaid)}
            onChange={(e) => updateProfile({ allowUnpaid: e.target.checked })}
          />
          Allow unpaid / flexible stipend during re-planning
        </label>
        <label className="inline-check">
          <input
            type="checkbox"
            checked={profile.useFeedbackWeights === true}
            onChange={(event) => updateProfile({ useFeedbackWeights: event.target.checked })}
            aria-describedby="hosted-ranking-policy"
          />
          Use my saved match feedback to adjust ranking weights
        </label>
      </div>
      <p className="match-note" id="hosted-ranking-policy">
        Off by default. When enabled, the next AI discovery run uses your latest assessment per role to adjust bounded skill and semantic weights. Explicit preferences and eligibility rules stay in force. Effective weights appear in each result’s scoring details.
      </p>
    </fieldset>
  );
}

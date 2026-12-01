import { useState } from 'react';
import { Check, FileText } from 'lucide-react';
import { addSource, uploadResume } from '../../lib/api/profile';
import { runDiscovery } from '../../lib/api/discovery';
import { useAppStore } from '../../store/useAppStore';

export function PortalProfileView() {
  const {
    profile,
    updateProfile,
    confirmProfile,
    sources,
    setSources,
    setView,
    agentRunning,
    activeAgentStep,
    agentLog,
    setProfileParsing,
  } = useAppStore();

  const [uploading, setUploading] = useState(false);
  const [importing, setImporting] = useState(false);
  const [source, setSource] = useState('');
  const [description, setDescription] = useState('');
  const [custom, setCustom] = useState('');
  const [addingCustom, setAddingCustom] = useState(false);
  const [newSkill, setNewSkill] = useState('');
  const [error, setError] = useState('');

  const readResume = async (file?: File) => {
    setError('');
    setUploading(true);
    setProfileParsing(true);
    try {
      const parsed = await uploadResume(file);
      updateProfile({
        ...parsed,
        rolesPreference: profile.rolesPreference,
        locationsPreference: profile.locationsPreference,
        workModesPreference: profile.workModesPreference,
        minStipend: profile.minStipend,
        allowUnpaid: profile.allowUnpaid,
        maxPackets: profile.maxPackets,
        useFeedbackWeights: profile.useFeedbackWeights,
        profileConfirmed: false,
      });
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setUploading(false);
      setProfileParsing(false);
    }
  };

  const importCsv = async (file: File) => {
    setError('');
    setImporting(true);
    try {
      if (file.size > 512_000) throw new Error('CSV files must be 500 KB or smaller.');
      await addSource({ csv_text: await file.text() });
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setImporting(false);
    }
  };

  const validateAndConfirm = () => {
    setError('');
    if (!profile.name.trim()) {
      setError('Enter your full name before confirming your profile.');
      return;
    }
    if (!profile.skills.length) {
      setError('Add at least one verified skill before confirming your profile.');
      return;
    }
    if (profile.gpa !== undefined && profile.gpaScale !== undefined && profile.gpa > profile.gpaScale) {
      setError(`GPA (${profile.gpa}) cannot exceed GPA scale (${profile.gpaScale}).`);
      return;
    }
    confirmProfile();
  };

  const start = async () => {
    setError('');
    if (!profile.profileConfirmed) {
      setError('Review your extracted education, skills, projects, and hard constraints, then click "Confirm profile & constraints" first.');
      return;
    }
    setImporting(true);
    try {
      if (source.trim()) {
        await addSource({ url: source.trim(), description: description.trim() });
        setSource('');
        setDescription('');
      }
      await runDiscovery();
      setView('app-discover');
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setImporting(false);
    }
  };

  const groups = [
    { values: ['SDE Intern', 'AI / ML Intern'], field: 'rolesPreference' },
    { values: ['Bengaluru', 'Remote'], field: 'locationsPreference' },
    { values: ['Python', 'React'], field: 'skillsPreference' },
    { values: profile.customPreferences ?? [], field: 'customPreferences' },
  ] as const;

  const workModes = ['remote', 'hybrid', 'onsite'] as const;

  return (
    <div className="scene-copy scene-copy--profile">
      <div className="scene-index">01 // Student Profile &amp; Data</div>
      <h1>Your <em>profile.</em></h1>

      <label
        className="resume-drop"
        onDragOver={(event) => event.preventDefault()}
        onDrop={(event) => {
          event.preventDefault();
          const file = event.dataTransfer.files[0];
          if (file && !uploading) void readResume(file);
        }}
      >
        <input
          type="file"
          aria-label="Upload résumé"
          accept=".pdf,.docx"
          disabled={uploading}
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) void readResume(file);
            event.target.value = '';
          }}
        />
        <FileText aria-hidden="true" />
        <span>{uploading ? 'Parsing résumé…' : 'Drop resume (PDF / DOCX)'}</span>
        <span>
          {profile.resumeParsed
            ? profile.rawFilename || `${profile.skills.length} skills extracted`
            : 'Or click to upload'}
        </span>
      </label>

      <div className="portal-inline-actions" style={{ marginTop: 10 }}>
        <button
          type="button"
          className="text-action"
          disabled={uploading || agentRunning}
          onClick={() => void readResume()}
        >
          Use Sample CS Student Resume
        </button>
        <span
          className="apply-badge"
          data-color={profile.profileConfirmed ? 'green' : 'amber'}
          role="status"
        >
          {profile.profileConfirmed
            ? 'Confirmed by student'
            : profile.resumeParsed
              ? 'Unconfirmed extraction — review & edit before discovery'
              : 'Profile unconfirmed'}
        </span>
      </div>

      <fieldset className="profile-editor" disabled={agentRunning}>
        <legend>Extracted profile &amp; education (editable)</legend>
        <div className="profile-grid">
          <label>
            Full name
            <input
              aria-label="Full name"
              value={profile.name}
              maxLength={160}
              onChange={(e) => updateProfile({ name: e.target.value })}
              placeholder="Student full name"
            />
          </label>
          <label>
            Email
            <input
              aria-label="Email"
              type="email"
              value={profile.email}
              maxLength={160}
              onChange={(e) => updateProfile({ email: e.target.value })}
              placeholder="student@university.edu"
            />
          </label>
          <label>
            Degree
            <input
              aria-label="Degree"
              value={profile.degree}
              maxLength={160}
              onChange={(e) => updateProfile({ degree: e.target.value })}
              placeholder="e.g. B.Tech"
            />
          </label>
          <label>
            Branch / discipline
            <input
              aria-label="Branch or discipline"
              value={profile.branch ?? ''}
              maxLength={160}
              onChange={(e) => updateProfile({ branch: e.target.value })}
              placeholder="e.g. Computer Science"
            />
          </label>
          <label>
            Institution
            <input
              aria-label="Institution"
              value={profile.institution ?? ''}
              maxLength={160}
              onChange={(e) => updateProfile({ institution: e.target.value })}
              placeholder="University name"
            />
          </label>
          <label>
            Graduation year
            <input
              aria-label="Graduation year"
              type="number"
              min={2020}
              max={2035}
              value={profile.graduationYear ?? ''}
              onChange={(e) => {
                const raw = e.target.value.trim();
                updateProfile({ graduationYear: raw ? Number(raw) : null });
              }}
              placeholder="2027"
            />
          </label>
          <label>
            GPA / CGPA
            <input
              aria-label="GPA or CGPA"
              type="number"
              step="0.1"
              min={0}
              max={10}
              value={profile.gpa ?? ''}
              onChange={(e) => {
                const raw = e.target.value.trim();
                updateProfile({ gpa: raw ? Number(raw) : undefined });
              }}
              placeholder="e.g. 8.5"
            />
          </label>
          <label>
            GPA scale
            <select
              aria-label="GPA scale"
              value={profile.gpaScale ?? 10}
              onChange={(e) => updateProfile({ gpaScale: Number(e.target.value) })}
            >
              <option value={10}>10.0 scale</option>
              <option value={4}>4.0 scale</option>
            </select>
          </label>
        </div>

        <div className="profile-subsection">
          <span className="profile-sublabel">Verified skills ({profile.skills.length})</span>
          <div className="profile-preference-options">
            {profile.skills.map((skill) => (
              <button
                key={skill}
                type="button"
                className="pill"
                aria-label={`Remove skill ${skill}`}
                onClick={() => updateProfile({ skills: profile.skills.filter((s) => s !== skill) })}
              >
                {skill} ×
              </button>
            ))}
          </div>
          <div className="custom-preference" style={{ marginTop: 8 }}>
            <input
              aria-label="Add skill"
              maxLength={80}
              value={newSkill}
              onChange={(e) => setNewSkill(e.target.value)}
              placeholder="Add skill (e.g. PyTorch)"
            />
            <button
              type="button"
              className="pill"
              onClick={() => {
                const trimmed = newSkill.trim();
                if (trimmed && !profile.skills.includes(trimmed)) {
                  updateProfile({ skills: [...profile.skills, trimmed].slice(0, 100) });
                }
                setNewSkill('');
              }}
            >
              Add skill
            </button>
          </div>
        </div>

        <label className="profile-subsection">
          Verified projects (one per line)
          <textarea
            aria-label="Verified projects"
            rows={4}
            value={(profile.projects ?? []).join('\n')}
            onChange={(e) =>
              updateProfile({
                projects: e.target.value
                  .split('\n')
                  .map((line) => line.trim())
                  .filter(Boolean)
                  .slice(0, 10),
              })
            }
            placeholder="Built a Python and SQL course planner..."
          />
        </label>
        <label>Skills explicitly absent (optional)
          <input aria-label="Skills explicitly absent" value={(profile.absentSkills || []).join(', ')} onChange={event => updateProfile({ absentSkills: event.target.value.split(',').map(skill => skill.trim()) })} />
        </label>
        <p>Unlisted skills remain unknown; only list a skill as absent when you explicitly confirm that.</p>
      </fieldset>

      <fieldset className="profile-preferences" disabled={agentRunning}>
        <legend>Career goals, preferences &amp; hard constraints</legend>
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

        <label className="inline-check"><input type="checkbox" checked={profile.hardWorkMode === true} onChange={event => updateProfile({ hardWorkMode: event.target.checked })} />Require selected work modes (otherwise a preference)</label>
        <label className="inline-check"><input type="checkbox" checked={profile.hardMinStipend === true} onChange={event => updateProfile({ hardMinStipend: event.target.checked })} />Require the stated minimum stipend (missing stipend needs review)</label>
        <div className="portal-inline-actions" style={{ marginTop: 10 }}>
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
              checked={false}
              disabled
              aria-describedby="hosted-ranking-policy"
            />
            Feedback-adjusted weights (Python workflow only)
          </label>
        </div>
        <p className="match-note" id="hosted-ranking-policy">The hosted portal uses the fixed documented ranking weights. Feedback-based adjustment and automated re-planning are not active in this interface.</p>
      </fieldset>

      <div className="portal-inline-actions" style={{ marginBottom: 14 }}>
        <button
          type="button"
          className={`pill ${profile.profileConfirmed ? '' : 'pill--light'}`}
          disabled={agentRunning || uploading}
          onClick={validateAndConfirm}
        >
          <Check size={14} aria-hidden="true" />
          {profile.profileConfirmed ? 'Profile & constraints confirmed' : 'Confirm profile & constraints'}
        </button>
      </div>

      <input
        className="source-input"
        aria-label="Optional internship URL"
        type="url"
        value={source}
        onChange={(event) => setSource(event.target.value)}
        placeholder="Paste internship URL or import CSV (optional)"
      />
      {source.trim() && (
        <textarea
          className="source-description"
          aria-label="Posting details"
          maxLength={4000}
          value={description}
          onChange={(event) => setDescription(event.target.value)}
          placeholder="Paste posting details to check fee and contact signals (optional)"
        />
      )}
      <div className="source-actions">
        <label className="text-action">
          Import CSV
          <input
            type="file"
            aria-label="Import listing CSV"
            accept=".csv,text/csv"
            disabled={agentRunning || importing}
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) void importCsv(file);
              event.target.value = '';
            }}
          />
        </label>
        {!!sources.length && (
          <button
            className="text-action"
            onClick={() => setSources([])}
            disabled={agentRunning || importing}
          >
            Clear {sources.length} imported
          </button>
        )}
      </div>

      {error && (
        <p className="upload-error" role="alert">
          {error}
        </p>
      )}

      <button
        className="pill pill--light profile-run"
        type="button"
        disabled={agentRunning || uploading || importing}
        onClick={() => void start()}
      >
        {agentRunning ? activeAgentStep : 'Run AI Discovery →'}
      </button>

      {!!agentLog.length && (
        <details className="match-details" open>
          <summary>Discovery trace ({agentLog.length} events)</summary>
          <ul>
            {agentLog.map((item, idx) => (
              <li key={`${item.step}-${idx}`}>
                <strong>{item.step}</strong> ({item.agent}): {item.message}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

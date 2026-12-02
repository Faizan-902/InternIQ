import { useState } from 'react';
import { useAppStore } from '../../store/useAppStore';

export function ProfileFields({ disabled }: { disabled: boolean }) {
  const { profile, updateProfile } = useAppStore();
  const [newSkill, setNewSkill] = useState('');

  return (
    <fieldset className="profile-editor" disabled={disabled}>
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
            max={profile.gpaScale ?? 100}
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
            value={profile.gpaScale ?? ''}
            onChange={(e) => updateProfile({ gpaScale: e.target.value ? Number(e.target.value) : undefined })}
          >
            <option value="">Unknown / not stated</option>
            <option value={10}>10.0 scale</option>
            <option value={4}>4.0 scale</option>
            <option value={100}>100-point / percentage scale</option>
          </select>
        </label>
      </div>

      {!!Object.keys(profile.fieldEvidence ?? {}).length && (
        <details className="match-details">
          <summary>Résumé source evidence — review before confirming</summary>
          <dl>{Object.entries(profile.fieldEvidence ?? {}).map(([field, evidence]) => (
            <div key={field}><dt>{field}</dt><dd>{evidence.snippet}</dd></div>
          ))}</dl>
        </details>
      )}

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
          rows={6}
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
      <label className="profile-subsection">
        Experience (one entry per line; confirm only factual statements)
        <textarea aria-label="Verified experience" rows={4}
          value={(profile.experience ?? []).join('\n')}
          onChange={(event) => updateProfile({ experience: event.target.value.split('\n').map(line => line.trim()).filter(Boolean).slice(0, 15) })} />
      </label>
      <label className="profile-subsection">
        Skills explicitly absent (optional)
        <input
          aria-label="Skills explicitly absent"
          value={(profile.absentSkills || []).join(', ')}
          onChange={(event) =>
            updateProfile({ absentSkills: event.target.value.split(',').map((skill) => skill.trim()) })
          }
          placeholder="e.g. Go, Rust (leave empty if unknown)"
        />
      </label>
      <p className="match-note">Unlisted skills remain unknown; only list a skill as absent when you explicitly confirm that.</p>
    </fieldset>
  );
}

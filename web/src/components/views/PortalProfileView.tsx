import { useState } from 'react';
import { FileText } from 'lucide-react';
import { addSource, runDiscovery, uploadResume } from '../../lib/portalApi';
import { useAppStore } from '../../store/useAppStore';

export function PortalProfileView() {
  const { profile, updateProfile, sources, setSources, setView, agentRunning, activeAgentStep, setProfileParsing } = useAppStore();
  const [uploading, setUploading] = useState(false);
  const [importing, setImporting] = useState(false);
  const [source, setSource] = useState('');
  const [description, setDescription] = useState('');
  const [custom, setCustom] = useState('');
  const [addingCustom, setAddingCustom] = useState(false);
  const [error, setError] = useState('');

  const readResume = async (file?: File) => {
    setError('');
    setUploading(true);
    setProfileParsing(true);
    try {
      const parsed = await uploadResume(file);
      updateProfile({
        ...parsed,
        factsConfirmed: false,
        rolesPreference: profile.rolesPreference,
        locationsPreference: profile.locationsPreference,
      });
    } catch (error) { setError((error as Error).message); }
    finally { setUploading(false); setProfileParsing(false); }
  };

  const importCsv = async (file: File) => {
    setError('');
    setImporting(true);
    try {
      if (file.size > 512_000) throw new Error('CSV files must be 500 KB or smaller.');
      await addSource({ csv_text: await file.text() });
    } catch (error) { setError((error as Error).message); }
    finally { setImporting(false); }
  };

  const start = async () => {
    setError('');
    setImporting(true);
    try {
      if (source.trim()) {
        await addSource({ url: source.trim(), description: description.trim() });
        setSource('');
        setDescription('');
      }
      await runDiscovery();
      setView('app-discover');
    } catch (error) { setError((error as Error).message); }
    finally { setImporting(false); }
  };

  const groups = [
    { values: ['SDE Intern', 'AI / ML Intern'], field: 'rolesPreference' },
    { values: ['Bengaluru', 'Remote'], field: 'locationsPreference' },
    { values: ['Python', 'React'], field: 'skillsPreference' },
    { values: profile.customPreferences ?? [], field: 'customPreferences' },
  ] as const;

  return (
    <div className="scene-copy scene-copy--profile">
      <div className="scene-index">01 // Student Profile &amp; Data</div>
      <h1>Your <em>profile.</em></h1>
      <label className="resume-drop" onDragOver={(event) => event.preventDefault()} onDrop={(event) => {
        event.preventDefault();
        const file = event.dataTransfer.files[0];
        if (file && !uploading) void readResume(file);
      }}>
        <input type="file" aria-label="Upload résumé" accept=".pdf,.docx" disabled={uploading} onChange={(event) => {
          const file = event.target.files?.[0];
          if (file) void readResume(file);
          event.target.value = '';
        }} />
        <FileText aria-hidden="true" />
        <span>{uploading ? 'Parsing résumé…' : 'Drop resume (PDF / DOCX)'}</span>
        <span>{profile.resumeParsed ? profile.rawFilename || `${profile.skills.length} skills extracted` : 'Or click to upload'}</span>
      </label>
      <button type="button" className="text-action" disabled={uploading || agentRunning} onClick={() => void readResume()}>
        Use Sample CS Student Resume
      </button>
      {profile.resumeParsed && <fieldset className="profile-review" disabled={agentRunning || uploading}>
        <legend>Review extracted facts</legend>
        <p>Correct these fields before confirming. Unlisted skills remain unknown.</p>
        {(['name', 'degree', 'branch', 'institution'] as const).map(field => <label key={field}>{({ name: 'Name', degree: 'Degree', branch: 'Branch', institution: 'Institution (if stated)' })[field]}<input value={profile[field] || ''} onChange={e => updateProfile({ [field]: e.target.value, factsConfirmed: false })} /></label>)}
        <label>Graduation year<input type="number" min="1900" max="2200" value={profile.graduationYear ?? ''} onChange={e => updateProfile({ graduationYear: e.target.value ? Number(e.target.value) : null, factsConfirmed: false })} /></label>
        <label>GPA (optional)<input type="number" min="0" max="10" step="0.01" value={profile.gpa ?? ''} onChange={e => updateProfile({ gpa: e.target.value ? Number(e.target.value) : undefined, factsConfirmed: false })} /></label>
        <label>GPA scale<select value={profile.gpaScale ?? ''} onChange={e => updateProfile({ gpaScale: e.target.value ? Number(e.target.value) : undefined, factsConfirmed: false })}><option value="">Not stated</option><option value="10">10</option><option value="4">4</option></select></label>
        <label>Skills (comma-separated)<input value={profile.skills.join(', ')} onChange={e => updateProfile({ skills: e.target.value.split(',').map(s => s.trim()), factsConfirmed: false })} /></label>
        <label>Skills explicitly absent (optional)<input value={(profile.absentSkills || []).join(', ')} onChange={e => updateProfile({ absentSkills: e.target.value.split(',').map(s => s.trim()), factsConfirmed: false })} /></label>
        <label>Project evidence (one statement per line)<textarea value={(profile.projects || []).join('\n')} onChange={e => updateProfile({ projects: e.target.value.split('\n').filter(Boolean), factsConfirmed: false })} /></label>
        <label className="profile-confirm"><input type="checkbox" checked={profile.factsConfirmed === true} onChange={e => updateProfile({ factsConfirmed: e.target.checked })} />I reviewed these facts and confirm they are accurate.</label>
      </fieldset>}
      <fieldset className="profile-preferences" disabled={agentRunning}>
        <legend>Career goals &amp; preferences</legend>
        <div className="profile-preference-options">
          {groups.flatMap(({ values, field }) => values.map((value) => {
            const active = profile[field] ?? [];
            return <button className="pill" key={`${field}-${value}`} type="button" aria-pressed={active.includes(value)}
              onClick={() => updateProfile({ [field]: active.includes(value) ? active.filter((item) => item !== value) : [...active, value] })}>
              {value}
            </button>;
          }))}
          <button className="pill" type="button" onClick={() => setAddingCustom(!addingCustom)}>+ Add custom</button>
        </div>
        {addingCustom && <form className="custom-preference" onSubmit={(event) => {
          event.preventDefault();
          const value = custom.trim();
          if (value) updateProfile({ customPreferences: [...new Set([...(profile.customPreferences ?? []), value])].slice(0, 20) });
          setCustom('');
          setAddingCustom(false);
        }}>
          <input aria-label="Custom preference" maxLength={60} value={custom} onChange={(event) => setCustom(event.target.value)} autoFocus />
          <button className="pill" type="submit">Add</button>
        </form>}
      </fieldset>
      <input className="source-input" aria-label="Optional internship URL" type="url" value={source}
        onChange={(event) => setSource(event.target.value)} placeholder="Paste internship URL or import CSV (optional)" />
      {source.trim() && <textarea className="source-description" aria-label="Posting details" maxLength={4000}
        value={description} onChange={(event) => setDescription(event.target.value)} placeholder="Paste posting details to check fee and contact signals (optional)" />}
      <div className="source-actions">
        <label className="text-action">Import CSV<input type="file" aria-label="Import listing CSV" accept=".csv,text/csv"
          disabled={agentRunning || importing} onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) void importCsv(file);
            event.target.value = '';
          }} /></label>
        {!!sources.length && <button className="text-action" onClick={() => setSources([])} disabled={agentRunning || importing}>Clear {sources.length} imported</button>}
      </div>
      {error && <p className="upload-error" role="alert">{error}</p>}
      <button className="pill pill--light profile-run" type="button" disabled={agentRunning || uploading || importing} onClick={() => void start()}>
        {agentRunning ? activeAgentStep : 'Run AI Discovery →'}
      </button>
    </div>
  );
}

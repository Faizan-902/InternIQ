import { useState } from 'react';
import { ProfileFields } from './ProfileFields';
import { PreferenceFields } from './PreferenceFields';
import { Check, FileText } from 'lucide-react';
import { addSource, uploadResume } from '../../lib/api/profile';
import { runDiscovery } from '../../lib/api/discovery';
import { INITIAL_PROFILE, useAppStore } from '../../store/useAppStore';

export function ProfilePage() {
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

  const [pendingResume, setPendingResume] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [hostedConsent, setHostedConsent] = useState(false);
  const [importing, setImporting] = useState(false);
  const [source, setSource] = useState('');
  const [description, setDescription] = useState('');
  const [error, setError] = useState('');

  const readResume = async (file?: File) => {
    setError('');
    if (file && !hostedConsent) {
      setPendingResume(file);
      return;
    }
    setPendingResume(null);
    setUploading(true);
    setProfileParsing(true);
    try {
      const parsed = await uploadResume(file, hostedConsent);
      updateProfile({
        branch: undefined,
        institution: undefined,
        currentYear: null,
        gpa: undefined,
        gpaScale: undefined,
        absentSkills: [],
        projects: [],
        experience: [],
        certifications: [],
        achievements: [],
        rawFilename: undefined,
        fieldEvidence: undefined,
        ...parsed,
        naturalLanguageGoal: profile.naturalLanguageGoal,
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

  const clearResume = () => {
    setError('');
    useAppStore.setState({
      profile: { ...INITIAL_PROFILE },
      packets: {},
      activeRunId: null,
    });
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

      <label className="profile-ai-consent">
        <input type="checkbox" checked={hostedConsent} disabled={uploading}
          onChange={(event) => setHostedConsent(event.target.checked)} />
        Allow the configured AI provider to process my résumé text for profile extraction. I will review the extracted fields before confirming them.
      </label>
      {profile.extractionMetadata && (
        <p role="status">Extraction: {profile.extractionMetadata.backend}{profile.extractionMetadata.actual_model ? ` · ${profile.extractionMetadata.actual_model}` : ''}. Fields require your review.</p>
      )}
      {profile.extractionWarnings?.map((warning) => <p key={warning} role="status">{warning}</p>)}

      {pendingResume && (
        <div role="status">
          <p>{pendingResume.name} is ready. Allow AI processing above, then extract your profile.</p>
          <button type="button" className="pill" disabled={!hostedConsent || uploading}
            onClick={() => void readResume(pendingResume)}>Extract résumé</button>
          <button type="button" className="text-action" onClick={() => setPendingResume(null)}>Cancel</button>
        </div>
      )}
      {error && <p className="upload-error" role="alert">{error}</p>}
      <div className="portal-inline-actions" style={{ marginTop: 10 }}>
        <button
          type="button"
          className="text-action"
          disabled={uploading || agentRunning}
          onClick={() => void readResume()}
        >
          Use Sample CS Student Resume
        </button>
        {(profile.resumeParsed || profile.rawFilename || profile.name) && (
          <button
            type="button"
            className="text-action"
            disabled={uploading || agentRunning}
            onClick={clearResume}
          >
            Remove résumé
          </button>
        )}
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

      <ProfileFields disabled={agentRunning} />
      <PreferenceFields disabled={agentRunning} />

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

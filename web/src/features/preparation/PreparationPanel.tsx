import { useEffect, useRef, useState } from 'react';
import { useAppStore } from '../../store/useAppStore';
import { assessPreparation, createPreparation, restorePreparation } from '../../lib/api/preparation';
import type { PreparationSession } from './types';

const evidenceLabels = { confirmed: 'Confirmed profile evidence', explicitly_absent: 'Explicitly marked absent — learning topic', unknown: 'No profile evidence — review, not proof of missing skill' };

export function PreparationPanel({ opportunityId }: { opportunityId: string }) {
  const profile = useAppStore(state => state.profile);
  const confirmed = Boolean(profile.profileConfirmed ?? profile.factsConfirmed);
  const profileKey = JSON.stringify(profile);
  const epoch = useRef(0);
  const [session, setSession] = useState<PreparationSession | null>(null);
  const [phase, setPhase] = useState<'idle'|'restoring'|'generating'|'assessing'>('idle');
  const [consent, setConsent] = useState(false);
  const [answers, setAnswers] = useState<Record<string,string>>({});
  const [error, setError] = useState('');
  const [activeQuestion, setActiveQuestion] = useState('');
  const busy = phase !== 'idle';

  useEffect(() => {
    const current = ++epoch.current;
    setSession(null); setAnswers({}); setError(''); setConsent(false);
    if (!confirmed) { setPhase('idle'); return; }
    setPhase('restoring');
    void restorePreparation(opportunityId).then(restored => {
      if (current === epoch.current) setSession(restored);
    }).catch(err => {
      if (current === epoch.current) setError((err as Error).message);
    }).finally(() => { if (current === epoch.current) setPhase('idle'); });
    // This ref is an async-generation counter, not a rendered DOM node.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    return () => { epoch.current++; };
  }, [opportunityId, profileKey, confirmed]);

  async function generate() {
    const current = epoch.current;
    setError(''); setPhase('generating');
    try {
      const created = await createPreparation(opportunityId, consent);
      if (current === epoch.current) { setSession(created); setAnswers({}); }
    } catch (err) { if (current === epoch.current) setError((err as Error).message); }
    finally { if (current === epoch.current) setPhase('idle'); }
  }

  async function assess(questionId: string) {
    if (!session) return;
    const current = epoch.current;
    setError(''); setPhase('assessing'); setActiveQuestion(questionId);
    try {
      const assessment = await assessPreparation(opportunityId, session.session_id, questionId, answers[questionId] ?? '', consent);
      if (current === epoch.current) setSession(previous => previous ? { ...previous, assessments: { ...previous.assessments, [questionId]: assessment } } : previous);
    } catch (err) { if (current === epoch.current) setError((err as Error).message); }
    finally { if (current === epoch.current) { setPhase('idle'); setActiveQuestion(''); } }
  }

  return <details className="preparation-panel match-details">
    <summary>Interview preparation &amp; skill practice</summary>
    <p>Practice for this role using your confirmed profile. This does not change eligibility, approve a packet or submit an application.</p>
    {!confirmed && <p role="status">Review and confirm your profile before preparing questions.</p>}
    <label className="inline-check">
      <input type="checkbox" checked={consent} disabled={busy || !confirmed} onChange={event => setConsent(event.target.checked)} />
      Allow the configured AI provider to process selected skill evidence, this role and answers I submit for interview practice. Answers and feedback are saved privately for up to 30 days and included in workspace export/deletion. Avoid personal or confidential details in answers.
    </label>
    <button type="button" className="pill" disabled={busy || !confirmed || !consent} onClick={() => void generate()}>
      {phase === 'generating' ? 'Generating practice questions…' : session ? 'Generate a new practice session' : 'Generate practice questions'}
    </button>
    {phase === 'restoring' && <p role="status">Loading your saved practice session…</p>}
    {error && <p className="upload-error" role="alert">{error}</p>}
    {session?.plan && <>
      <p className="match-note">{session.plan.notice} {session.plan.metadata.actual_model ? `Model: ${session.plan.metadata.actual_model}. ` : ''}Session expires {new Date(session.expires_at * 1000).toLocaleDateString()}.</p>
      {session.plan.questions.map((question,index) => {
        const assessment = session.assessments[question.question_id];
        return <section key={question.question_id} className="preparation-question" aria-labelledby={`prep-${question.question_id}`}>
          <h3 id={`prep-${question.question_id}`}>{index+1}. {question.topic.skill}</h3>
          <p className="match-note">{evidenceLabels[question.topic.evidence_status]}</p>
          <p>{question.question}</p>
          <details><summary>Assessment criteria</summary><ul>{question.criteria.map(criterion => <li key={criterion.criterion_id}>{criterion.description}</li>)}</ul></details>
          <label>Your practice answer
            <textarea aria-label={`Answer to question ${index+1}`} rows={5} maxLength={8000} value={answers[question.question_id] ?? ''} disabled={busy}
              onChange={event => { setAnswers(previous => ({ ...previous, [question.question_id]: event.target.value })); setSession(previous => {
                if (!previous) return previous;
                const remaining = { ...previous.assessments }; delete remaining[question.question_id];
                return { ...previous, assessments: remaining };
              }); }} />
          </label>
          <button type="button" className="pill" disabled={busy || !consent || !answers[question.question_id]?.trim()} onClick={() => void assess(question.question_id)}>
            {phase === 'assessing' && activeQuestion === question.question_id ? 'Assessing submitted answer…' : 'Assess this answer'}
          </button>
          {assessment && <div role="status" className="preparation-feedback">
            <p>{assessment.score_percent === null ? 'No reliable rubric score available.' : `Advisory rubric score: ${assessment.score_percent}% (${assessment.evaluated_criteria}/${assessment.total_criteria} criteria evaluated).`}</p>
            <p>Met: {assessment.met} · Partial: {assessment.partial} · Not demonstrated: {assessment.not_demonstrated} · Uncertain: {assessment.uncertain}</p>
            <ul>{assessment.judgments.map(judgment => <li key={judgment.criterion_id}>
              {question.criteria.find(c => c.criterion_id === judgment.criterion_id)?.description}: {judgment.verdict.replaceAll('_',' ')}
              {judgment.answer_quote && <blockquote>{judgment.answer_quote}</blockquote>}
            </li>)}</ul>
            <p className="match-note">{assessment.notice}</p>
            {!!assessment.next_steps.length && <ul>{assessment.next_steps.map(step => <li key={step}>{step}</li>)}</ul>}
          </div>}
        </section>;
      })}
      <h3>Suggested preparation exercises</h3>
      <ul>{session.plan.tasks.map((task,index) => <li key={index}>{session.plan?.topics.find(topic => topic.topic_id === task.topic_id)?.skill}: {task.action} ({task.minutes} minutes)</li>)}</ul>
    </>}
  </details>;
}

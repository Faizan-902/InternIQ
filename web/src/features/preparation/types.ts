import { z } from 'zod';

const text = z.string().max(2000);
export const topicSchema = z.object({ topic_id: text, skill: text, evidence_status: z.enum(['confirmed', 'explicitly_absent', 'unknown']), origin: text });
const criterionSchema = z.object({ criterion_id: text, description: text });
const metadataSchema = z.object({ provider: text.optional(), actual_model: text.optional() }).passthrough();
export const assessmentSchema = z.object({
  question_id: text,
  judgments: z.array(z.object({ criterion_id: text, verdict: z.enum(['met','partial','not_demonstrated','uncertain']), answer_quote: text.nullable() })).min(2).max(4),
  score_percent: z.number().min(0).max(100).nullable(), evaluated_criteria: z.number().int().nonnegative(), total_criteria: z.number().int().positive(),
  met: z.number().int().nonnegative(), partial: z.number().int().nonnegative(), not_demonstrated: z.number().int().nonnegative(), uncertain: z.number().int().nonnegative(),
  evidence_coverage: z.number().min(0).max(1), next_steps: z.array(text).max(4), metadata: metadataSchema, notice: text,
});
export const preparationSessionSchema = z.object({
  session_id: z.string().max(80), status: z.enum(['ready','generating','failed']), listing_id: text,
  plan: z.object({ questions: z.array(z.object({ question_id: text, topic: topicSchema, kind: text, question: text, criteria: z.array(criterionSchema).min(2).max(4) })).length(3),
    tasks: z.array(z.object({ topic_id: text, action: text, minutes: z.number().int().min(5).max(120) })).max(5),
    topics: z.array(topicSchema).max(30), metadata: metadataSchema, notice: text }).nullable(),
  assessments: z.record(z.string(), assessmentSchema), created_at: z.number(), expires_at: z.number(),
});
export type PreparationSession = z.infer<typeof preparationSessionSchema>;
export type AnswerAssessment = z.infer<typeof assessmentSchema>;

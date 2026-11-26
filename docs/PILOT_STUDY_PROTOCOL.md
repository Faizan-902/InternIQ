# Pilot study collection protocol

The analysis code is ready for measured observations. Existing eight-session results are synthetic examples. A collector must conduct the sessions before reporting measured performance or satisfaction.

## Preparation

Recruit 5–10 consenting students and assign anonymous IDs. Use the same frozen listing corpus for both conditions. Record the corpus version, reference date, machine/browser, and task instructions in a separate session log. Avoid names, emails, and resume contents in the exported measurements.

Generate blank records with the following command. It refuses to overwrite an existing file.

    .venv/bin/python eval/pilot_study.py --template /tmp/interniq-pilot-records.json

## Paired tasks

1. Explain the task and allow the same practice time for both conditions.
2. Ask each student to shortlist eligible, suitable internships and prepare one application packet.
3. Alternate order using the generated record. Odd participants work manually first, even participants use InternIQ first.
4. Start the timer when the task begins. Stop when the student has a shortlist and a reviewable packet.
5. Record both elapsed times in minutes, including correction time. Retain incomplete-session notes separately and do not replace missing values with estimates.
6. Ask the four survey questions after the paired session. Record integer responses from 1 to 5 using the wording in eval/pilot_study.py.
7. Record discipline and verify that every ID represents a distinct student.

Use a fixed task rubric and document exclusions and interruptions. Manual and assisted sessions should use identical evidence and opportunities. Do not submit applications during the study.

## Analysis

Supply the completed array of records.

    .venv/bin/python eval/pilot_study.py --input /tmp/interniq-pilot-records.json --output-dir /tmp/interniq-measured-results

The output reports paired time reductions, dispersion, satisfaction distributions, sample size, and order balance. Importing data labels it as supplied measurements. That label does not authenticate the collection process. Retain consent and timing logs privately and report the collection method with the findings.

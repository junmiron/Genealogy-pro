# Spec Delta

## ADDED Requirements

### Requirement: The access method is derived from observed facts

The system SHALL derive each source's method as api, http, browser, assisted or manual from its access profile, and MUST show the method with the reason for it. Missing, unknown or unfavourable facts MUST resolve to manual.

#### Scenario: A permitted source with an image captcha is assisted

- **WHEN** a source's terms allow access and its barrier is an image captcha
- **THEN** the method is assisted

#### Scenario: Forbidding terms mean manual

- **WHEN** a source's terms forbid automated access and no written permission is recorded
- **THEN** the method is manual even if the page would work in a browser

#### Scenario: A login means manual

- **WHEN** a source requires a login
- **THEN** the method is manual

#### Scenario: An old check expires

- **WHEN** a profile's check date is more than 180 days old
- **THEN** the method is manual and the reason says the source needs a new audit

#### Scenario: A user-added source is manual

- **WHEN** a source was added by the user and has no profile
- **THEN** the method is manual

### Requirement: Unattended access needs permission

The system SHALL search a source without a user action only when its terms allow it or the site's written permission is recorded, and robots rules do not disallow it. When terms are silent, an owner decision MAY permit one search for each explicit user action and MUST NOT permit more. An owner decision MUST NOT override terms that forbid.

#### Scenario: Silent terms and no decision

- **WHEN** a source's terms say nothing about automated access and nothing else is recorded
- **THEN** the method is manual

#### Scenario: Silent terms with an owner decision

- **WHEN** the user has recorded a decision for a source whose terms are silent
- **THEN** a search runs only on a user action and never unattended

#### Scenario: A decision cannot override a prohibition

- **WHEN** an owner decision is recorded for a source whose terms forbid automated access
- **THEN** the method stays manual

### Requirement: The access audit stays within what it observes

The audit MUST NOT submit searches to a source whose terms forbid automated access, MUST stop at the first captcha, login or block without attempting to pass it, MUST NOT disguise the browser, MUST space its requests, and MUST NOT send a name taken from the user's database.

#### Scenario: The audit meets a captcha

- **WHEN** a search page asks for a captcha
- **THEN** the audit records the barrier and stops for that source

#### Scenario: The audit meets a forbidding source

- **WHEN** a source's recorded terms forbid automated access
- **THEN** the audit requests nothing beyond its terms and robots rules and asks the user to try the link

#### Scenario: The audit uses made-up search terms

- **WHEN** the audit tests whether a link pre-fills a search
- **THEN** it uses a fixed test name rather than a person from the database

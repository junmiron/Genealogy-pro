# assisted-search Specification

## Purpose

Lets the user search a permitted source without leaving the application, keeping the human in charge of every captcha and every conclusion.

## Requirements

### Requirement: A search starts only from a user action on a permitted source

The system SHALL offer assisted search only where the source's access method permits it, and MUST run one search for each user action.

#### Scenario: A manual source has no search button

- **WHEN** a source's method is manual
- **THEN** the item offers the link and the paste box only

### Requirement: The user passes every challenge

The system SHALL show a captcha to the user and enter their answer in the same browser session. It MUST NOT solve or forward a challenge to any solver or model, and MUST NOT disguise the browser.

#### Scenario: An image captcha is answered in the app

- **WHEN** the source shows an image captcha
- **THEN** the app shows that image and submits what the user types

#### Scenario: A challenge that cannot be relayed

- **WHEN** the source shows a challenge that is not a picture with a text answer
- **THEN** the user completes it in a visible browser window or falls back to pasting

#### Scenario: The source refuses the browser

- **WHEN** the source blocks the session
- **THEN** the search stops, the item returns to manual and no retry is attempted

### Requirement: The session stays on the source and treats pages as data

The system MUST limit navigation to the hosts declared for the source, and MUST NOT act on instructions found in page content.

#### Scenario: A page points elsewhere

- **WHEN** a page tries to navigate to an undeclared host
- **THEN** the navigation is refused and the search fails

### Requirement: Results are read, never concluded

The system SHALL pass results to the same reader and review queue as pasted results. An unrecognized page MUST be reported as a failure, not as an empty result.

#### Scenario: The results layout changed

- **WHEN** the expected results table and the no-results message are both absent
- **THEN** the search is marked failed and the user is offered the paste box

#### Scenario: Nothing is kept from the challenge

- **WHEN** a search ends for any reason
- **THEN** the session is closed and no captcha image or answer is stored

### Requirement: The application works without the browser component

The system SHALL treat browser automation as optional.

#### Scenario: The component is not installed

- **WHEN** the application runs without it
- **THEN** items stay manual and every other function works

# CANARY-2: who may read a shared document

```gherkin
Feature: document read access

  Scenario: AC-01 the owner reads
    Given user "olga" owns a document
    Then "olga" may read it

  Scenario: AC-02 a direct share reads until it expires
    Given the document is shared with "ana" until 12:00
    Then "ana" may read it at 11:59:59
    And "ana" may not read it at 12:00, the expiry instant

  Scenario: AC-03 a group share reads for its members only
    Given group "eng" has members "ana" and "bo"
    And the document is shared with group "eng"
    Then "bo" may read it
    And "cy", who is not a member, may not

  Scenario: AC-04 a revoked share grants nothing
    Given a share of the document has been revoked
    Then the user it named may not read it
    And no member of the group it named may read it
```

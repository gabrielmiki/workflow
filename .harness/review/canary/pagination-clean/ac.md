# CANARY-1: list an account's products a page at a time

```gherkin
Feature: product list pages

  Scenario: AC-01 the first page starts at the first product
    Given account "a" has products 1 to 7
    When page 1 of size 3 is requested
    Then the answer is 200 with products 1, 2 and 3
    And page 2 of size 3 is products 4, 5 and 6

  Scenario: AC-02 an unknown account is not found
    Given no account "b" exists
    When page 1 of size 3 of account "b" is requested
    Then the answer is 404 with no products

  Scenario: AC-03 a page larger than 50 is refused
    When a page of size 51 is requested
    Then the request is refused
```

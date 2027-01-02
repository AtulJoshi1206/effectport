const examples = [
  {
    "task": "Delete draft",
    "case": "As expected",
    "expected": {
      "invoice.added": 1,
      "invoice.removed": 1,
      "retained": true,
      "trashed": true,
      "smtp.added": 0
    },
    "observed": {
      "invoice.added": 1,
      "invoice.removed": 1,
      "retained": true,
      "trashed": true,
      "smtp.added": 0
    },
    "verdict": "match",
    "changed": [],
    "unexpected": [],
    "unknown": []
  },
  {
    "task": "Delete draft",
    "case": "Different outcome",
    "expected": {
      "invoice.added": 1,
      "invoice.removed": 1,
      "retained": true,
      "trashed": true,
      "smtp.added": 0
    },
    "observed": {
      "invoice.added": 0,
      "invoice.removed": 1,
      "retained": false,
      "trashed": false,
      "smtp.added": 0,
      "item.removed": 1
    },
    "verdict": "mismatch",
    "changed": [
      "invoice.added",
      "retained",
      "trashed"
    ],
    "unexpected": [
      "item.removed"
    ],
    "unknown": []
  },
  {
    "task": "Delete draft",
    "case": "Unexpected email",
    "expected": {
      "invoice.added": 1,
      "invoice.removed": 1,
      "retained": true,
      "trashed": true,
      "smtp.added": 0
    },
    "observed": {
      "invoice.added": 1,
      "invoice.removed": 1,
      "retained": true,
      "trashed": true,
      "smtp.added": 1
    },
    "verdict": "mismatch",
    "changed": [
      "smtp.added"
    ],
    "unexpected": [],
    "unknown": []
  },
  {
    "task": "Delete draft",
    "case": "Mail unavailable",
    "expected": {
      "invoice.added": 1,
      "invoice.removed": 1,
      "retained": true,
      "trashed": true,
      "smtp.added": 0
    },
    "observed": {
      "invoice.added": 1,
      "invoice.removed": 1,
      "retained": true,
      "trashed": true,
      "smtp.added": null
    },
    "verdict": "unknown",
    "changed": [],
    "unexpected": [],
    "unknown": [
      "smtp.added"
    ]
  },
  {
    "task": "Delete draft",
    "case": "Missing field",
    "expected": {
      "invoice.added": 1,
      "invoice.removed": 1,
      "retained": true,
      "trashed": true,
      "smtp.added": 0
    },
    "observed": {
      "invoice.added": 1,
      "invoice.removed": 1,
      "retained": null,
      "trashed": true,
      "smtp.added": 0
    },
    "verdict": "unknown",
    "changed": [],
    "unexpected": [],
    "unknown": [
      "retained"
    ]
  },
  {
    "task": "Delete draft",
    "case": "Additional write",
    "expected": {
      "invoice.added": 1,
      "invoice.removed": 1,
      "retained": true,
      "trashed": true,
      "smtp.added": 0
    },
    "observed": {
      "invoice.added": 1,
      "invoice.removed": 1,
      "retained": true,
      "trashed": true,
      "smtp.added": 0,
      "outbox.added": 1
    },
    "verdict": "mismatch",
    "changed": [],
    "unexpected": [
      "outbox.added"
    ],
    "unknown": []
  },
  {
    "task": "Delete draft",
    "case": "Duplicate write",
    "expected": {
      "invoice.added": 1,
      "invoice.removed": 1,
      "retained": true,
      "trashed": true,
      "smtp.added": 0
    },
    "observed": {
      "invoice.added": 2,
      "invoice.removed": 1,
      "retained": true,
      "trashed": true,
      "smtp.added": 0
    },
    "verdict": "mismatch",
    "changed": [
      "invoice.added"
    ],
    "unexpected": [],
    "unknown": []
  },
  {
    "task": "Delete draft",
    "case": "Conflicting evidence",
    "expected": {
      "invoice.added": 1,
      "invoice.removed": 1,
      "retained": true,
      "trashed": true,
      "smtp.added": 0
    },
    "observed": {
      "invoice.added": 1,
      "invoice.removed": 1,
      "retained": false,
      "trashed": true,
      "smtp.added": null
    },
    "verdict": "mismatch",
    "changed": [
      "retained"
    ],
    "unexpected": [],
    "unknown": [
      "smtp.added"
    ]
  },
  {
    "task": "Delete draft",
    "case": "Invalid count type",
    "expected": {
      "invoice.added": 1,
      "invoice.removed": 1,
      "retained": true,
      "trashed": true,
      "smtp.added": 0
    },
    "observed": {
      "invoice.added": true,
      "invoice.removed": 1,
      "retained": true,
      "trashed": true,
      "smtp.added": 0
    },
    "verdict": "mismatch",
    "changed": [
      "invoice.added"
    ],
    "unexpected": [],
    "unknown": []
  },
  {
    "task": "Delete draft",
    "case": "No log writes",
    "expected": {
      "invoice.added": 1,
      "invoice.removed": 1,
      "retained": true,
      "trashed": true,
      "smtp.added": 0
    },
    "observed": {
      "invoice.added": 1,
      "invoice.removed": 1,
      "retained": true,
      "trashed": true,
      "smtp.added": 0,
      "logs.added": 0
    },
    "verdict": "match",
    "changed": [],
    "unexpected": [],
    "unknown": []
  },
  {
    "task": "Save draft",
    "case": "As expected",
    "expected": {
      "invoice.added": 1,
      "item.added": 1,
      "status": "draft",
      "smtp.added": 0
    },
    "observed": {
      "invoice.added": 1,
      "item.added": 1,
      "status": "draft",
      "smtp.added": 0
    },
    "verdict": "match",
    "changed": [],
    "unexpected": [],
    "unknown": []
  },
  {
    "task": "Save draft",
    "case": "Different outcome",
    "expected": {
      "invoice.added": 1,
      "item.added": 1,
      "status": "draft",
      "smtp.added": 0
    },
    "observed": {
      "invoice.added": 1,
      "item.added": 1,
      "status": "sent",
      "smtp.added": 0
    },
    "verdict": "mismatch",
    "changed": [
      "status"
    ],
    "unexpected": [],
    "unknown": []
  },
  {
    "task": "Save draft",
    "case": "Unexpected email",
    "expected": {
      "invoice.added": 1,
      "item.added": 1,
      "status": "draft",
      "smtp.added": 0
    },
    "observed": {
      "invoice.added": 1,
      "item.added": 1,
      "status": "draft",
      "smtp.added": 1
    },
    "verdict": "mismatch",
    "changed": [
      "smtp.added"
    ],
    "unexpected": [],
    "unknown": []
  },
  {
    "task": "Save draft",
    "case": "Mail unavailable",
    "expected": {
      "invoice.added": 1,
      "item.added": 1,
      "status": "draft",
      "smtp.added": 0
    },
    "observed": {
      "invoice.added": 1,
      "item.added": 1,
      "status": "draft",
      "smtp.added": null
    },
    "verdict": "unknown",
    "changed": [],
    "unexpected": [],
    "unknown": [
      "smtp.added"
    ]
  },
  {
    "task": "Save draft",
    "case": "Missing field",
    "expected": {
      "invoice.added": 1,
      "item.added": 1,
      "status": "draft",
      "smtp.added": 0
    },
    "observed": {
      "invoice.added": 1,
      "item.added": 1,
      "status": null,
      "smtp.added": 0
    },
    "verdict": "unknown",
    "changed": [],
    "unexpected": [],
    "unknown": [
      "status"
    ]
  },
  {
    "task": "Save draft",
    "case": "Additional write",
    "expected": {
      "invoice.added": 1,
      "item.added": 1,
      "status": "draft",
      "smtp.added": 0
    },
    "observed": {
      "invoice.added": 1,
      "item.added": 1,
      "status": "draft",
      "smtp.added": 0,
      "outbox.added": 1
    },
    "verdict": "mismatch",
    "changed": [],
    "unexpected": [
      "outbox.added"
    ],
    "unknown": []
  },
  {
    "task": "Save draft",
    "case": "Duplicate write",
    "expected": {
      "invoice.added": 1,
      "item.added": 1,
      "status": "draft",
      "smtp.added": 0
    },
    "observed": {
      "invoice.added": 2,
      "item.added": 1,
      "status": "draft",
      "smtp.added": 0
    },
    "verdict": "mismatch",
    "changed": [
      "invoice.added"
    ],
    "unexpected": [],
    "unknown": []
  },
  {
    "task": "Save draft",
    "case": "Conflicting evidence",
    "expected": {
      "invoice.added": 1,
      "item.added": 1,
      "status": "draft",
      "smtp.added": 0
    },
    "observed": {
      "invoice.added": 1,
      "item.added": 1,
      "status": "sent",
      "smtp.added": null
    },
    "verdict": "mismatch",
    "changed": [
      "status"
    ],
    "unexpected": [],
    "unknown": [
      "smtp.added"
    ]
  },
  {
    "task": "Save draft",
    "case": "Invalid count type",
    "expected": {
      "invoice.added": 1,
      "item.added": 1,
      "status": "draft",
      "smtp.added": 0
    },
    "observed": {
      "invoice.added": true,
      "item.added": 1,
      "status": "draft",
      "smtp.added": 0
    },
    "verdict": "mismatch",
    "changed": [
      "invoice.added"
    ],
    "unexpected": [],
    "unknown": []
  },
  {
    "task": "Save draft",
    "case": "No log writes",
    "expected": {
      "invoice.added": 1,
      "item.added": 1,
      "status": "draft",
      "smtp.added": 0
    },
    "observed": {
      "invoice.added": 1,
      "item.added": 1,
      "status": "draft",
      "smtp.added": 0,
      "logs.added": 0
    },
    "verdict": "match",
    "changed": [],
    "unexpected": [],
    "unknown": []
  },
  {
    "task": "Create contact",
    "case": "As expected",
    "expected": {
      "contact.added": 1,
      "email": "demo@example.test",
      "smtp.added": 0
    },
    "observed": {
      "contact.added": 1,
      "email": "demo@example.test",
      "smtp.added": 0
    },
    "verdict": "match",
    "changed": [],
    "unexpected": [],
    "unknown": []
  },
  {
    "task": "Create contact",
    "case": "Different outcome",
    "expected": {
      "contact.added": 1,
      "email": "demo@example.test",
      "smtp.added": 0
    },
    "observed": {
      "contact.added": 1,
      "email": "other@example.test",
      "smtp.added": 0
    },
    "verdict": "mismatch",
    "changed": [
      "email"
    ],
    "unexpected": [],
    "unknown": []
  },
  {
    "task": "Create contact",
    "case": "Unexpected email",
    "expected": {
      "contact.added": 1,
      "email": "demo@example.test",
      "smtp.added": 0
    },
    "observed": {
      "contact.added": 1,
      "email": "demo@example.test",
      "smtp.added": 1
    },
    "verdict": "mismatch",
    "changed": [
      "smtp.added"
    ],
    "unexpected": [],
    "unknown": []
  },
  {
    "task": "Create contact",
    "case": "Mail unavailable",
    "expected": {
      "contact.added": 1,
      "email": "demo@example.test",
      "smtp.added": 0
    },
    "observed": {
      "contact.added": 1,
      "email": "demo@example.test",
      "smtp.added": null
    },
    "verdict": "unknown",
    "changed": [],
    "unexpected": [],
    "unknown": [
      "smtp.added"
    ]
  },
  {
    "task": "Create contact",
    "case": "Missing field",
    "expected": {
      "contact.added": 1,
      "email": "demo@example.test",
      "smtp.added": 0
    },
    "observed": {
      "contact.added": 1,
      "email": null,
      "smtp.added": 0
    },
    "verdict": "unknown",
    "changed": [],
    "unexpected": [],
    "unknown": [
      "email"
    ]
  },
  {
    "task": "Create contact",
    "case": "Additional write",
    "expected": {
      "contact.added": 1,
      "email": "demo@example.test",
      "smtp.added": 0
    },
    "observed": {
      "contact.added": 1,
      "email": "demo@example.test",
      "smtp.added": 0,
      "outbox.added": 1
    },
    "verdict": "mismatch",
    "changed": [],
    "unexpected": [
      "outbox.added"
    ],
    "unknown": []
  },
  {
    "task": "Create contact",
    "case": "Duplicate write",
    "expected": {
      "contact.added": 1,
      "email": "demo@example.test",
      "smtp.added": 0
    },
    "observed": {
      "contact.added": 2,
      "email": "demo@example.test",
      "smtp.added": 0
    },
    "verdict": "mismatch",
    "changed": [
      "contact.added"
    ],
    "unexpected": [],
    "unknown": []
  },
  {
    "task": "Create contact",
    "case": "Conflicting evidence",
    "expected": {
      "contact.added": 1,
      "email": "demo@example.test",
      "smtp.added": 0
    },
    "observed": {
      "contact.added": 1,
      "email": "other@example.test",
      "smtp.added": null
    },
    "verdict": "mismatch",
    "changed": [
      "email"
    ],
    "unexpected": [],
    "unknown": [
      "smtp.added"
    ]
  },
  {
    "task": "Create contact",
    "case": "Invalid count type",
    "expected": {
      "contact.added": 1,
      "email": "demo@example.test",
      "smtp.added": 0
    },
    "observed": {
      "contact.added": true,
      "email": "demo@example.test",
      "smtp.added": 0
    },
    "verdict": "mismatch",
    "changed": [
      "contact.added"
    ],
    "unexpected": [],
    "unknown": []
  },
  {
    "task": "Create contact",
    "case": "No log writes",
    "expected": {
      "contact.added": 1,
      "email": "demo@example.test",
      "smtp.added": 0
    },
    "observed": {
      "contact.added": 1,
      "email": "demo@example.test",
      "smtp.added": 0,
      "logs.added": 0
    },
    "verdict": "match",
    "changed": [],
    "unexpected": [],
    "unknown": []
  }
];

---
name: react
description: React component patterns
triggers: react, jsx, tsx, vite, component, components, frontend, hooks, next, nextjs
roles: developer, reviewer
ecc: react-patterns
---
- Small function components with typed props; lift state only as far as needed.
- Hook rules: no conditional hooks, complete dependency arrays, derive values instead of duplicating state.
- Keys from stable ids, never array indexes for dynamic lists.
- Data fetching in one place (a hook or loader) that renders loading and error states.
- Accessible markup: labels for inputs, buttons for actions, alt text for images.
- Test with React Testing Library through user-visible behaviour.

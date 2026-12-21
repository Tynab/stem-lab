# stem-lab-fe

Next.js 16 + TypeScript web app for STEM Reasoning Lab. It talks to the API in
[`../stem-lab-be`](../stem-lab-be).

Screens:

- **Phòng học AI:** pick a maths, physics or chemistry challenge (or type your own), write your working
  and final answer, choose direct / guided / self-consistency mode and get the analysis: verified
  answer, confidence, progressive hints, solution checkpoints, feedback on your own answer,
  misconceptions and follow-up questions.
- **Lộ trình của tôi:** recent analyses with the result of your own answer.
- **Thành tích:** streaks, accuracy and mastery per skill.
- **Sổ tay kiến thức:** placeholder, not built yet.

```bash
npm ci
cp .env.example .env.local   # NEXT_PUBLIC_API_BASE_URL=http://localhost:8001/api
npm run dev                  # http://localhost:3001
npm run lint && npm run typecheck && npm run build
```

`NEXT_PUBLIC_API_BASE_URL` is read at build time. The browser calls the API directly with
`credentials: "include"`, so the API's `BACKEND_CORS_ORIGINS` must list this app's origin.

See the [project README](../README.md) for Docker and configuration.

"use client";

import {
  Atom,
  Beaker,
  BookOpenCheck,
  BrainCircuit,
  Check,
  ChevronRight,
  CircleAlert,
  FlaskConical,
  Gauge,
  GraduationCap,
  Lightbulb,
  LoaderCircle,
  LogOut,
  Menu,
  Microscope,
  Orbit,
  PencilLine,
  RefreshCcw,
  Send,
  Sigma,
  Sparkles,
  Target,
  Trophy,
  X,
  Zap,
} from "lucide-react";
import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";

import {
  ApiError,
  getAttempts,
  getDashboard,
  getHealth,
  getProblems,
  login,
  logout,
  reasonAboutProblem,
  refreshSession,
  register,
  setSessionExpiredHandler,
} from "@/lib/api";
import type {
  AttemptRead,
  DashboardRead,
  HealthRead,
  ProblemRead,
  ReasoningMode,
  ReasoningResponse,
  Subject,
  UserRead,
} from "@/types/api";

const subjectMeta: Record<Subject, { label: string; short: string; icon: typeof Sigma }> = {
  math: { label: "Toán học", short: "Toán", icon: Sigma },
  physics: { label: "Vật lý", short: "Lý", icon: Orbit },
  chemistry: { label: "Hóa học", short: "Hóa", icon: FlaskConical },
};

type View = "lab" | "history" | "achievements";

const viewTitles: Record<View, string> = {
  lab: "Phòng học AI",
  history: "Lộ trình của tôi",
  achievements: "Thành tích",
};

const modeTitles: Record<ReasoningMode, string> = {
  direct: "Nhanh",
  guided: "Có hướng dẫn",
  self_consistency: "Kiểm chứng sâu",
};

const modes: Array<{
  id: ReasoningMode;
  title: string;
  description: string;
  icon: typeof Zap;
}> = [
  {
    id: "direct",
    title: "Nhanh",
    description: "Một lời giải ngắn",
    icon: Zap,
  },
  {
    id: "guided",
    title: "Có hướng dẫn",
    description: "Checkpoint từng bước",
    icon: Lightbulb,
  },
  {
    id: "self_consistency",
    title: "Kiểm chứng sâu",
    description: "Nhiều lời giải, tốn 1 lượt mỗi mẫu",
    icon: BrainCircuit,
  },
];

export default function Home() {
  const [health, setHealth] = useState<HealthRead | null>(null);
  const [problems, setProblems] = useState<ProblemRead[]>([]);
  const [subject, setSubject] = useState<Subject>("math");
  const [selectedId, setSelectedId] = useState("");
  const [customMode, setCustomMode] = useState(false);
  const [customProblem, setCustomProblem] = useState("");
  const [studentAnswer, setStudentAnswer] = useState("");
  const [studentFinal, setStudentFinal] = useState("");
  const [view, setView] = useState<View>("lab");
  const [attempts, setAttempts] = useState<AttemptRead[] | null>(null);
  const [mode, setMode] = useState<ReasoningMode>("guided");
  const [samples, setSamples] = useState(5);
  const [result, setResult] = useState<ReasoningResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [mobileNav, setMobileNav] = useState(false);
  const [user, setUser] = useState<UserRead | null>(null);
  const [dashboard, setDashboard] = useState<DashboardRead | null>(null);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [authName, setAuthName] = useState("");
  const [authEmail, setAuthEmail] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [authGrade, setAuthGrade] = useState(10);

  const filteredProblems = useMemo(
    () => problems.filter((problem) => problem.subject === subject),
    [problems, subject],
  );

  const selectedProblem = useMemo(
    () => problems.find((problem) => problem.id === selectedId) ?? filteredProblems[0] ?? null,
    [filteredProblems, problems, selectedId],
  );

  useEffect(() => {
    let cancelled = false;
    async function bootstrap() {
      try {
        // A failed health check only means the status chip is unknown; still try to restore the session.
        const nextHealth = await getHealth().catch(() => null);
        if (cancelled) return;
        setHealth(nextHealth);
        let session;
        try {
          session = await refreshSession();
        } catch {
          return;
        }
        if (cancelled) return;
        setUser(session.user);
        const [nextProblems, nextDashboard] = await Promise.all([getProblems(), getDashboard()]);
        if (cancelled) return;
        setProblems(nextProblems);
        setDashboard(nextDashboard);
        const firstMath = nextProblems.find((problem) => problem.subject === "math");
        if (firstMath) setSelectedId(firstMath.id);
      } catch (exception) {
        if (!cancelled) setError(toError(exception));
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    void bootstrap();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    setSessionExpiredHandler(() => {
      setUser(null);
      setDashboard(null);
      setAttempts(null);
      setResult(null);
      setAuthMode("login");
      setError("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
    });
    return () => setSessionExpiredHandler(null);
  }, []);

  useEffect(() => {
    if (!mobileNav) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMobileNav(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileNav]);

  const loadHistory = useCallback(async () => {
    try {
      setAttempts(await getAttempts());
    } catch (exception) {
      setError(toError(exception));
    }
  }, []);

  function openView(next: View) {
    setView(next);
    setMobileNav(false);
    setError(null);
    if (next === "history") void loadHistory();
    if (next === "achievements") void getDashboard().then(setDashboard).catch((exception) => setError(toError(exception)));
  }

  async function handleAuth(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const session = authMode === "login"
        ? await login(authEmail, authPassword)
        : await register({
            email: authEmail,
            name: authName,
            password: authPassword,
            role: "student",
            grade: authGrade,
          });
      setUser(session.user);
      setAuthPassword("");
      if (!health) void getHealth().then(setHealth).catch(() => undefined);
      setView("lab");
      const [nextProblems, nextDashboard] = await Promise.all([getProblems(), getDashboard()]);
      setProblems(nextProblems);
      setDashboard(nextDashboard);
      const firstMath = nextProblems.find((problem) => problem.subject === "math");
      if (firstMath) {
        setSubject("math");
        setSelectedId(firstMath.id);
      }
    } catch (exception) {
      setError(toError(exception));
    } finally {
      setBusy(false);
    }
  }

  async function handleLogout() {
    try {
      await logout();
    } finally {
      setUser(null);
      setDashboard(null);
      setProblems([]);
      setAttempts(null);
      setResult(null);
      setStudentAnswer("");
      setStudentFinal("");
      setView("lab");
    }
  }

  function selectSubject(nextSubject: Subject) {
    setSubject(nextSubject);
    const first = problems.find((problem) => problem.subject === nextSubject);
    setSelectedId(first?.id ?? "");
    setCustomMode(false);
    setResult(null);
    setStudentAnswer("");
    setStudentFinal("");
    setMobileNav(false);
    setView("lab");
  }

  function selectProblem(problem: ProblemRead) {
    setSubject(problem.subject);
    setSelectedId(problem.id);
    setCustomMode(false);
    setResult(null);
    setStudentAnswer("");
    setStudentFinal("");
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const problemText = customMode ? customProblem.trim() : selectedProblem?.prompt ?? "";
    if (!problemText) {
      setError("Hãy chọn hoặc nhập một đề bài.");
      return;
    }

    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const bankProblem = customMode ? null : selectedProblem;
      const response = await reasonAboutProblem({
        problem_id: bankProblem?.id,
        problem: problemText,
        subject,
        // Custom problems are pitched at the student's own grade.
        grade: bankProblem?.grade ?? user?.grade ?? 10,
        difficulty: bankProblem?.difficulty ?? "intermediate",
        mode,
        student_answer: studentAnswer.trim() || undefined,
        student_final_answer: studentFinal.trim() || undefined,
        samples: mode === "self_consistency" ? samples : undefined,
      });
      setResult(response);
      setAttempts(null);
      setDashboard(await getDashboard());
    } catch (exception) {
      setError(toError(exception));
      if (exception instanceof ApiError && exception.status === 429) {
        void getDashboard().then(setDashboard).catch(() => undefined);
      }
    } finally {
      setBusy(false);
    }
  }

  const SubjectIcon = subjectMeta[subject].icon;
  const modelReady = health?.model_ready ?? false;
  const masteryScore = Math.round(dashboard?.mastery_score ?? 0);
  const callsNeeded = mode === "self_consistency" ? samples : 1;
  const limitReached = Boolean(
    dashboard && dashboard.daily_limit > 0 && dashboard.used_today + callsNeeded > dashboard.daily_limit,
  );
  const initials = user?.name.split(/\s+/).slice(-2).map((part) => part[0]).join("").toUpperCase() || "ST";

  if (loading) {
    return <div className="authShell"><LoaderCircle className="spin" size={30} /><span>Đang khởi động STEM Reasoning Lab…</span></div>;
  }

  if (!user) {
    return (
      <main className="authShell">
        <section className="authCard">
          <div className="authBrand"><Atom size={26} /><span>STEM Reasoning Lab</span></div>
          <span className="eyebrow">AI STEM COACH</span>
          <h1>{authMode === "login" ? "Tiếp tục hành trình học" : "Tạo hồ sơ học tập"}</h1>
          <p>Kết quả, chuỗi ngày học và mức thành thạo của em sẽ được lưu an toàn.</p>
          {error ? <div className="errorBanner" role="alert"><CircleAlert size={18} /><span>{error}</span></div> : null}
          <form className="authForm" onSubmit={handleAuth}>
            {authMode === "register" ? (
              <>
                <label>Họ và tên<input value={authName} onChange={(event) => setAuthName(event.target.value)} required minLength={2} /></label>
                <label>Khối lớp
                  <select value={authGrade} onChange={(event) => setAuthGrade(Number(event.target.value))}>
                    {[6, 7, 8, 9, 10, 11, 12].map((grade) => <option key={grade} value={grade}>Lớp {grade}</option>)}
                  </select>
                </label>
              </>
            ) : null}
            <label>Email<input type="email" value={authEmail} onChange={(event) => setAuthEmail(event.target.value)} required autoComplete="email" /></label>
            <label>Mật khẩu<input type="password" value={authPassword} onChange={(event) => setAuthPassword(event.target.value)} required minLength={8} autoComplete={authMode === "login" ? "current-password" : "new-password"} /></label>
            <button className="reasonButton" type="submit" disabled={busy}>
              {busy ? <LoaderCircle className="spin" size={20} /> : <GraduationCap size={20} />}
              {authMode === "login" ? "Đăng nhập" : "Tạo tài khoản"}
            </button>
          </form>
          <button className="authSwitch" type="button" onClick={() => { setAuthMode(authMode === "login" ? "register" : "login"); setError(null); }}>
            {authMode === "login" ? "Chưa có tài khoản? Đăng ký" : "Đã có tài khoản? Đăng nhập"}
          </button>
        </section>
      </main>
    );
  }

  return (
    <div className="appShell">
      <aside className={`sideRail ${mobileNav ? "sideRailOpen" : ""}`} aria-label="Thanh bên">
        <div className="brandBlock">
          <div className="brandMark">
            <Atom size={25} />
          </div>
          <div>
            <strong>Reasoning Lab</strong>
            <span>STEM learning system</span>
          </div>
          <button className="mobileClose" type="button" onClick={() => setMobileNav(false)} aria-label="Đóng menu">
            <X size={20} />
          </button>
        </div>

        <nav className="sideNav" aria-label="Điều hướng chính">
          {(
            [
              ["lab", Microscope],
              ["history", Target],
              ["achievements", Trophy],
            ] as const
          ).map(([id, Icon]) => (
            <button
              key={id}
              className={`navItem ${view === id ? "navItemActive" : ""}`}
              type="button"
              aria-current={view === id ? "page" : undefined}
              onClick={() => openView(id)}
            >
              <Icon size={19} />
              {viewTitles[id]}
            </button>
          ))}
          <button className="navItem navItemSoon" type="button" disabled title="Tính năng đang được phát triển">
            <BookOpenCheck size={19} />
            Sổ tay kiến thức
            <small>Sắp có</small>
          </button>
        </nav>


        <div className="railSection">
          <span className="railLabel">Môn học</span>
          {(Object.keys(subjectMeta) as Subject[]).map((item) => {
            const meta = subjectMeta[item];
            const Icon = meta.icon;
            return (
              <button
                key={item}
                className={`subjectNav ${subject === item ? "subjectNavActive" : ""}`}
                type="button"
                onClick={() => selectSubject(item)}
              >
                <span className={`subjectDot subjectDot-${item}`}>
                  <Icon size={16} />
                </span>
                {meta.label}
                <ChevronRight size={15} />
              </button>
            );
          })}
        </div>

        <div className="masteryCard">
          <div className="masteryTop">
            <Gauge size={18} />
            <span>Mức thành thạo</span>
            <strong>{masteryScore}%</strong>
          </div>
          <div className="progressTrack">
            <span style={{ width: `${masteryScore}%` }} />
          </div>
          <p>
            {dashboard?.correct_attempts ?? 0}/{dashboard?.checked_attempts ?? 0} lần tự giải đúng
            {dashboard && dashboard.daily_limit > 0 ? ` · đã dùng ${dashboard.used_today}/${dashboard.daily_limit} lượt hôm nay` : ""}
          </p>
        </div>

        <div className="studentCard">
          <div className="avatar">{initials}</div>
          <div>
            <strong>{user.name}</strong>
            <span>{user.role === "student" ? "Học sinh" : "Giáo viên"}{user.grade ? ` · Lớp ${user.grade}` : ""}</span>
          </div>
          <button className="logoutButton" type="button" onClick={() => void handleLogout()} aria-label="Đăng xuất"><LogOut size={17} /></button>
        </div>
      </aside>

      {mobileNav ? <button className="navScrim" type="button" onClick={() => setMobileNav(false)} aria-label="Đóng menu" /> : null}

      <main className="mainCanvas">
        <header className="topBar">
          <button className="mobileMenu" type="button" onClick={() => setMobileNav(true)} aria-label="Mở menu">
            <Menu size={22} />
          </button>
          <div className="crumb">
            <span>{viewTitles[view]}</span>
            {view === "lab" ? (
              <>
                <ChevronRight size={14} />
                <strong>{subjectMeta[subject].label}</strong>
              </>
            ) : null}
          </div>
          <div className="topActions">
            <div className={`modelStatus ${modelReady ? "modelStatusReady" : ""}`}>
              <span />
              {health ? (modelReady ? "OpenAI sẵn sàng" : "Cần OpenAI API key") : "Backend offline"}
            </div>
            <div className="streak">
              <Sparkles size={16} />
              {dashboard?.current_streak ?? 0} ngày
            </div>
          </div>
        </header>

        <div className="contentWrap">
          {view === "lab" ? (
          <section className="heroStrip">
            <div>
              <span className="eyebrow">AI STEM COACH</span>
              <h1>Đừng chỉ tìm đáp án.<br />Hãy hiểu vì sao.</h1>
              <p>
                Tự giải trước, nhận gợi ý đúng lúc và để AI kiểm chứng từng bước suy luận.
              </p>
            </div>
            <div className="heroOrbit" aria-hidden="true">
              <div className="orbitRing orbitRingOne" />
              <div className="orbitRing orbitRingTwo" />
              <div className="orbitCore">
                <SubjectIcon size={32} />
              </div>
              <span className="particle particleOne" />
              <span className="particle particleTwo" />
              <span className="particle particleThree" />
            </div>
          </section>
          ) : null}

          {error ? (
            <div className="errorBanner" role="alert">
              <CircleAlert size={19} />
              <span>{error}</span>
              <button type="button" onClick={() => setError(null)} aria-label="Đóng thông báo">
                <X size={17} />
              </button>
            </div>
          ) : null}

          {view === "history" ? (
            <HistoryView attempts={attempts} onRefresh={() => void loadHistory()} onStart={() => openView("lab")} />
          ) : view === "achievements" ? (
            <AchievementsView dashboard={dashboard} />
          ) : (
          <div className="workspaceGrid">
            <section className="problemColumn">
              <div className="sectionHeading">
                <div>
                  <span className="sectionKicker">Bước 1</span>
                  <h2>Chọn thử thách</h2>
                </div>
                <button
                  className={`customToggle ${customMode ? "customToggleActive" : ""}`}
                  type="button"
                  onClick={() => {
                    setCustomMode((value) => !value);
                    setResult(null);
                  }}
                >
                  <PencilLine size={16} />
                  {customMode ? "Dùng bài có sẵn" : "Nhập đề riêng"}
                </button>
              </div>

              {loading ? (
                <div className="loadingCard">
                  <LoaderCircle className="spin" size={24} />
                  Đang tải phòng học…
                </div>
              ) : customMode ? (
                <div className="customProblemCard">
                  <label htmlFor="custom-problem">Đề bài của em</label>
                  <textarea
                    id="custom-problem"
                    maxLength={6000}
                    value={customProblem}
                    onChange={(event) => setCustomProblem(event.target.value)}
                    placeholder="Ví dụ: Một vật được ném thẳng đứng với vận tốc ban đầu…"
                    rows={7}
                  />
                  <span>Bài tự nhập được kiểm tra bằng self-consistency, chưa có đáp án chuẩn.</span>
                </div>
              ) : (
                <div className="challengeList">
                  {filteredProblems.map((problem, index) => (
                    <button
                      className={`challengeCard ${selectedProblem?.id === problem.id ? "challengeCardActive" : ""}`}
                      aria-pressed={selectedProblem?.id === problem.id}
                      key={problem.id}
                      type="button"
                      onClick={() => selectProblem(problem)}
                    >
                      <span className="challengeIndex">{String(index + 1).padStart(2, "0")}</span>
                      <span className="challengeBody">
                        <span className="challengeMeta">
                          {problem.topic} · Lớp {problem.grade} · {difficultyLabel(problem.difficulty)}
                        </span>
                        <strong>{problem.title}</strong>
                        <span>{problem.prompt}</span>
                        <span className="skillRow">
                          {problem.skills.slice(0, 3).map((skill) => <em key={skill}>{skill}</em>)}
                        </span>
                      </span>
                      <span className="timeBadge">{problem.estimated_minutes} phút</span>
                    </button>
                  ))}
                </div>
              )}

              <form className="answerPanel" onSubmit={handleSubmit}>
                <div className="sectionHeading compactHeading">
                  <div>
                    <span className="sectionKicker">Bước 2</span>
                    <h2>Trình bày cách làm</h2>
                  </div>
                  <span className="optionalLabel">Không bắt buộc</span>
                </div>
                <label className="visuallyHidden" htmlFor="student-work">Cách làm của em</label>
                <textarea
                  id="student-work"
                  value={studentAnswer}
                  onChange={(event) => setStudentAnswer(event.target.value)}
                  placeholder="Viết các bước em đã thử. AI sẽ tìm đúng điểm em đang vướng…"
                  rows={5}
                  maxLength={3000}
                />
                <label className="finalAnswerField">
                  <span>Đáp án cuối của em</span>
                  <input
                    value={studentFinal}
                    onChange={(event) => setStudentFinal(event.target.value)}
                    placeholder={customMode ? "Ví dụ: 12 m/s" : "Ví dụ: 27, 0,5 hoặc 2H₂ + O₂ → 2H₂O"}
                    maxLength={200}
                  />
                  <small>
                    {customMode
                      ? "Bài tự nhập chưa có đáp án chuẩn nên không được chấm tự động."
                      : "Hệ thống so đáp án này với đáp án chuẩn để tính mức thành thạo."}
                  </small>
                </label>

                <div className="modeHeader">
                  <span>Chế độ suy luận</span>
                  {mode === "self_consistency" ? (
                    <label>
                      {samples} mẫu
                      <input
                        type="range"
                        min={3}
                        max={9}
                        step={2}
                        value={samples}
                        onChange={(event) => setSamples(Number(event.target.value))}
                      />
                    </label>
                  ) : null}
                </div>
                <div className="modeGrid">
                  {modes.map((item) => {
                    const Icon = item.icon;
                    return (
                      <button
                        className={`modeCard ${mode === item.id ? "modeCardActive" : ""}`}
                        type="button"
                        aria-pressed={mode === item.id}
                        key={item.id}
                        onClick={() => setMode(item.id)}
                      >
                        <Icon size={19} />
                        <span>
                          <strong>{item.title}</strong>
                          <small>{item.description}</small>
                        </span>
                        {mode === item.id ? <Check size={15} /> : null}
                      </button>
                    );
                  })}
                </div>

                {limitReached ? (
                  <p className="limitNote" role="status">
                    Lượt này cần {callsNeeded} lượt nhưng hôm nay em chỉ còn{" "}
                    {Math.max(0, (dashboard?.daily_limit ?? 0) - (dashboard?.used_today ?? 0))}. Hãy chọn chế độ ít mẫu hơn
                    hoặc quay lại vào ngày mai nhé.
                  </p>
                ) : null}
                <button className="reasonButton" type="submit" disabled={busy || loading || !health || limitReached}>
                  {busy ? <LoaderCircle className="spin" size={20} /> : <BrainCircuit size={20} />}
                  {busy ? "AI đang đối chiếu các hướng giải…" : "Phân tích bài làm"}
                  {!busy ? <Send size={17} /> : null}
                </button>
              </form>
            </section>

            <aside className="labColumn">
              <div className="labHeader">
                <div>
                  <span className="sectionKicker">Bước 3</span>
                  <h2>Kết quả phòng lab</h2>
                </div>
                {result ? (
                  <button type="button" onClick={() => setResult(null)} aria-label="Làm lại">
                    <RefreshCcw size={17} />
                  </button>
                ) : null}
              </div>

              {!result ? (
                <div className="emptyLab">
                  <div className="emptyLabIcon">
                    <Beaker size={34} />
                    <span />
                  </div>
                  <strong>Chưa có phân tích</strong>
                  <p>Chọn bài, thử giải và để AI kiểm tra reasoning của em.</p>
                  <div className="labPromise">
                    <span><Check size={14} /> Gợi ý tăng dần</span>
                    <span><Check size={14} /> Kiểm chứng đáp án</span>
                    <span><Check size={14} /> Chẩn đoán lỗi tư duy</span>
                  </div>
                </div>
              ) : (
                <ResultPanel
                  key={result.attempt_id ?? "result"}
                  result={result}
                  onFollowUp={(question) => {
                    setCustomMode(true);
                    setCustomProblem(question);
                    setStudentAnswer("");
                    setStudentFinal("");
                    setResult(null);
                    window.scrollTo({ top: 240, behavior: "smooth" });
                  }}
                />
              )}
            </aside>
          </div>
          )}
        </div>
      </main>
    </div>
  );
}

function ResultPanel({
  result,
  onFollowUp,
}: {
  result: ReasoningResponse;
  onFollowUp: (question: string) => void;
}) {
  const confidence = Math.round(result.confidence * 100);
  const verified = result.verification.passed === true;
  // Without the student's own answer, keep the result hidden so the hints are worth trying first.
  const [revealed, setRevealed] = useState(result.student_verified !== null);

  return (
    <div className="resultStack">
      <div className={`verificationCard ${verified ? "verificationPassed" : "verificationCaution"}`}>
        <div className="verificationIcon">
          {verified ? <Check size={22} /> : <CircleAlert size={22} />}
        </div>
        <div>
          <span>{verified ? "ĐÃ KIỂM CHỨNG" : "CẦN ĐỐI CHIẾU"}</span>
          {revealed ? (
            <>
              <strong>{result.final_answer}</strong>
              <p>{result.verification.message}</p>
            </>
          ) : (
            <>
              <p>Đáp án đang được ẩn. Hãy thử các gợi ý bên dưới trước.</p>
              <button className="revealButton" type="button" onClick={() => setRevealed(true)}>
                Hiện đáp án
              </button>
            </>
          )}
        </div>
        <div className="confidenceRing" style={{ "--confidence": `${confidence * 3.6}deg` } as React.CSSProperties}>
          <span>{confidence}%</span>
        </div>
      </div>

      <div className="conceptBlock">
        <span className="resultLabel">Khái niệm trọng tâm</span>
        <div className="conceptChips">
          {result.concepts.map((concept) => <span key={concept}>{concept}</span>)}
        </div>
      </div>

      {result.hints.length ? (
        <div className="hintsBlock">
          <span className="resultLabel">Gợi ý mở dần</span>
          {result.hints.map((hint, index) => (
            <details key={`${hint}-${index}`}>
              <summary>
                <span>{index + 1}</span>
                Mở gợi ý {index + 1}
              </summary>
              <p>{hint}</p>
            </details>
          ))}
        </div>
      ) : null}

      <div className="stepsBlock">
        <span className="resultLabel">Lộ trình lời giải</span>
        <div className="timeline">
          {result.solution_steps.map((step, index) => (
            <article key={`${step.title}-${index}`} className="stepCard">
              <span className="stepNumber">{index + 1}</span>
              <div>
                <strong>{step.title}</strong>
                <p>{step.explanation}</p>
                <span className="checkpoint">
                  <Lightbulb size={14} />
                  {step.checkpoint}
                </span>
              </div>
            </article>
          ))}
        </div>
      </div>

      <div className="feedbackCard">
        <GraduationCap size={20} />
        <div>
          <span className="resultLabel">
            Phản hồi cho em
            {result.student_verified === true ? <em className="studentBadge studentBadgeRight">Em làm đúng</em> : null}
            {result.student_verified === false ? <em className="studentBadge studentBadgeWrong">Chưa đúng</em> : null}
          </span>
          <p>{result.student_feedback}</p>
        </div>
      </div>

      {result.misconception ? (
        <div className="misconceptionCard">
          <CircleAlert size={19} />
          <div>
            <span className="resultLabel">Điểm dễ nhầm</span>
            <p>{result.misconception}</p>
          </div>
        </div>
      ) : null}

      {result.candidates.length > 1 ? (
        <div className="consensusCard">
          <div className="consensusHeading">
            <BrainCircuit size={18} />
            <span>Self-consistency · {result.candidates.length} mẫu</span>
          </div>
          <div className="candidateList">
            {result.candidates.map((candidate, index) => (
              <span key={`${candidate.answer}-${index}`} className={candidate.verified ? "candidateVerified" : ""}>
                #{index + 1} {candidate.answer}
                {candidate.verified ? <Check size={12} /> : null}
              </span>
            ))}
          </div>
        </div>
      ) : null}

      <div className="followUpBlock">
        <span className="resultLabel">Thử thách tiếp theo</span>
        {result.follow_up_questions.map((question, index) => (
          <button type="button" key={`${question}-${index}`} onClick={() => onFollowUp(question)}>
            <span>{index + 1}</span>
            {question}
            <ChevronRight size={15} />
          </button>
        ))}
      </div>
    </div>
  );
}

function HistoryView({
  attempts,
  onRefresh,
  onStart,
}: {
  attempts: AttemptRead[] | null;
  onRefresh: () => void;
  onStart: () => void;
}) {
  return (
    <section className="panelView" aria-labelledby="history-title">
      <div className="sectionHeading">
        <div>
          <span className="sectionKicker">Lịch sử</span>
          <h2 id="history-title">Các lượt phân tích gần đây</h2>
        </div>
        <button className="customToggle" type="button" onClick={onRefresh}>
          <RefreshCcw size={16} />
          Tải lại
        </button>
      </div>
      {attempts === null ? (
        <div className="loadingCard">
          <LoaderCircle className="spin" size={24} />
          Đang tải lịch sử…
        </div>
      ) : attempts.length === 0 ? (
        <div className="emptyLab">
          <strong>Chưa có lượt nào</strong>
          <p>Hãy chọn một thử thách và để AI phân tích bài làm của em.</p>
          <button className="reasonButton" type="button" onClick={onStart}>
            <Microscope size={18} /> Vào phòng học
          </button>
        </div>
      ) : (
        <ul className="historyList">
          {attempts.map((attempt) => (
            <li key={attempt.id} className="historyItem">
              <span className={`subjectDot subjectDot-${attempt.subject}`}>
                {(() => {
                  const Icon = subjectMeta[attempt.subject].icon;
                  return <Icon size={16} />;
                })()}
              </span>
              <div className="historyBody">
                <strong>{attempt.problem_title}</strong>
                <span>
                  {subjectMeta[attempt.subject].short} · {modeTitles[attempt.mode] ?? attempt.mode} ·{" "}
                  {formatDate(attempt.created_at)}
                </span>
                {attempt.final_answer ? <span>Đáp án AI: {attempt.final_answer}</span> : null}
              </div>
              <span className={`historyStatus historyStatus-${attemptTone(attempt)}`}>{attemptLabel(attempt)}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function AchievementsView({ dashboard }: { dashboard: DashboardRead | null }) {
  if (!dashboard) {
    return (
      <div className="loadingCard">
        <LoaderCircle className="spin" size={24} />
        Đang tải thành tích…
      </div>
    );
  }
  const accuracy = dashboard.checked_attempts
    ? Math.round((100 * dashboard.correct_attempts) / dashboard.checked_attempts)
    : 0;
  const stats: Array<[string, string]> = [
    ["Chuỗi hiện tại", `${dashboard.current_streak} ngày`],
    ["Chuỗi dài nhất", `${dashboard.longest_streak} ngày`],
    ["Lượt phân tích", String(dashboard.total_attempts)],
    ["Tự giải đúng", `${dashboard.correct_attempts}/${dashboard.checked_attempts} (${accuracy}%)`],
  ];
  return (
    <section className="panelView" aria-labelledby="achievements-title">
      <div className="sectionHeading">
        <div>
          <span className="sectionKicker">Tiến bộ</span>
          <h2 id="achievements-title">Thành tích của em</h2>
        </div>
      </div>
      <div className="statGrid">
        {stats.map(([label, value]) => (
          <div key={label} className="statCard">
            <span>{label}</span>
            <strong>{value}</strong>
          </div>
        ))}
      </div>
      <div className="sectionHeading compactHeading">
        <div>
          <span className="sectionKicker">Kỹ năng</span>
          <h2>Mức thành thạo theo kỹ năng</h2>
        </div>
      </div>
      {dashboard.mastery.length === 0 ? (
        <p className="mutedNote">
          Ghi đáp án cuối khi giải các bài có sẵn để hệ thống chấm và theo dõi từng kỹ năng của em.
        </p>
      ) : (
        <ul className="skillList">
          {dashboard.mastery.map((item) => (
            <li key={`${item.subject}-${item.skill}`}>
              <div>
                <strong>{item.skill}</strong>
                <span>
                  {subjectMeta[item.subject].short} · đúng {item.correct_count}/{item.attempts_count}
                </span>
              </div>
              <div className="progressTrack" aria-hidden="true">
                <span style={{ width: `${Math.round(item.score)}%` }} />
              </div>
              <em>{Math.round(item.score)}%</em>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function attemptTone(attempt: AttemptRead): "good" | "bad" | "neutral" {
  if (attempt.status === "failed") return "bad";
  if (attempt.student_verified === true) return "good";
  if (attempt.student_verified === false) return "bad";
  return "neutral";
}

function attemptLabel(attempt: AttemptRead): string {
  if (attempt.status === "failed") return "Lỗi";
  if (attempt.status === "processing") return "Đang xử lý";
  if (attempt.student_verified === true) return "Em làm đúng";
  if (attempt.student_verified === false) return "Chưa đúng";
  return "Đã phân tích";
}

function formatDate(value: string): string {
  return new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short" }).format(new Date(value));
}

function difficultyLabel(value: ProblemRead["difficulty"]): string {
  return {
    foundation: "Nền tảng",
    intermediate: "Vận dụng",
    advanced: "Nâng cao",
  }[value];
}

function toError(exception: unknown): string {
  return exception instanceof Error ? exception.message : "Đã xảy ra lỗi không xác định.";
}

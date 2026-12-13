<script lang="ts">
  import { onMount, tick } from 'svelte';
  import type { createLogin } from './model';
  import friends from '../../static/characters/valley-friends.webp';
  import mobileFriends from '../../static/characters/valley-friends-mobile.webp';
  import { BrandMark } from '../../shared/ui/brand';
  import Starfall from './Starfall.svelte';
  import './login.css';

  let { model }: { model: ReturnType<typeof createLogin> } = $props();
  let registering = $derived($model.mode === 'register');
  let loginInput: HTMLInputElement;
  let passwordInput: HTMLInputElement;
  let confirmInput: HTMLInputElement;
  let loginTab: HTMLButtonElement;
  let registerTab: HTMLButtonElement;

  let passwordVisible = $state(false);

  function selectMode(mode: "login" | "register") {
    passwordVisible = false;
    model.select(mode);
  }

  function switchTab(event: KeyboardEvent) {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const next = event.key === "End" || (event.key !== "Home" && !registering);
    selectMode(next ? "register" : "login");
    (next ? registerTab : loginTab).focus();
  }

  onMount(() => {
    void model.check();
    return model.destroy;
  });

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    passwordVisible = false;
    const result = await model.submit({ login: loginInput.value.trim(), password: passwordInput.value }, confirmInput.value);
    if (!result) return;
    await tick();
    if (result.clearPasswords) {
      passwordInput.value = '';
      confirmInput.value = '';
    }
    const inputs = { login: loginInput, password: passwordInput, confirm: confirmInput };
    inputs[result.focus].focus();
  }
</script>

{#snippet lock()}
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <rect x="4.5" y="10" width="15" height="11" rx="3" />
    <path d="M8 10V7a4 4 0 0 1 8 0v3m-4 4v3" />
  </svg>
{/snippet}

<main class="auth">
  <section class="auth-scene" aria-labelledby="valleyTitle">
    <a class="auth-brand" href="/" aria-label="Смешарики AI"><BrandMark /></a>
    <Starfall />
    <div class="auth-intro">
      <h1 id="valleyTitle">Сказки из <span>Ромашковой долины</span></h1>
      <p>Сочиняй, читай и слушай сказки<br /> с любимыми героями</p>
    </div>
    <picture class="auth-friends">
      <source media="(width < 900px)" srcset={mobileFriends} />
      <img src={friends} alt="Смешарики" width="1344" height="756" fetchpriority="high" />
    </picture>
  </section>

  <div class="auth-layout">
    <section class="auth-card" aria-labelledby="authTitle">
      <h2 id="authTitle">{registering ? "Давай знакомиться!" : "С возвращением!"}</h2>

      <div class="auth-tabs" role="tablist" aria-label="Вход или регистрация">
        <button type="button" role="tab" id="authTabLogin" data-mode="login" aria-selected={!registering} aria-controls="authPanel" tabindex={registering ? -1 : 0} bind:this={loginTab} disabled={$model.busy} onkeydown={switchTab} onclick={() => selectMode('login')}>Вход</button>
        <button type="button" role="tab" id="authTabRegister" data-mode="register" aria-selected={registering} aria-controls="authPanel" tabindex={registering ? 0 : -1} bind:this={registerTab} disabled={$model.busy} onkeydown={switchTab} onclick={() => selectMode('register')}>Регистрация</button>
      </div>

      <div id="authPanel" role="tabpanel" aria-labelledby={registering ? "authTabRegister" : "authTabLogin"}>
        <form class="auth-form" id="authForm" method="post" novalidate aria-busy={$model.busy} onsubmit={submit}>
          <div class="auth-field">
            <label for="authLogin">Логин</label>
            <div class="auth-control">
              <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="8" r="4" /><path d="M4.5 20c0-7 15-7 15 0" /></svg>
              <input id="authLogin" bind:this={loginInput} disabled={$model.busy} aria-invalid={$model.errors.login ? true : undefined} name="login" type="text" autocomplete="username" autocapitalize="none" spellcheck="false" maxlength="32" aria-describedby="authLoginError" placeholder="Например, krosh_7" required />
            </div>
            <p class="auth-field-error" class:auth-field-hint={registering && !$model.errors.login} id="authLoginError">{$model.errors.login ?? (registering ? "3–32 знака. Латиница, цифры, «_», «.» и «-»" : "")}</p>
          </div>
          <div class="auth-field">
            <label for="authPassword">Пароль</label>
            <div class="auth-control">
              {@render lock()}
              <input id="authPassword" bind:this={passwordInput} disabled={$model.busy} aria-invalid={$model.errors.password ? true : undefined} name="password" type={passwordVisible ? "text" : "password"} autocomplete={registering ? "new-password" : "current-password"} maxlength="128" aria-describedby="authPasswordError" placeholder={registering ? "От 8 символов" : "Введи пароль"} required />
              <button type="button" class="auth-reveal" disabled={$model.busy} aria-controls="authPassword"
                aria-label={passwordVisible ? "Скрыть пароль" : "Показать пароль"}
                onclick={() => passwordVisible = !passwordVisible}>
                <svg viewBox="0 0 24 24" aria-hidden="true">
                  <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z" />
                  <circle cx="12" cy="12" r="3" />
                  {#if passwordVisible}<path d="M3 3l18 18" />{/if}
                </svg>
              </button>
            </div>
            <p class="auth-field-error" id="authPasswordError">{$model.errors.password ?? ""}</p>
          </div>
          <div class="auth-field" id="authConfirmField" hidden={!registering}>
            <label for="authConfirm">Повтори пароль</label>
            <div class="auth-control">
              {@render lock()}
              <input id="authConfirm" bind:this={confirmInput} required={registering} disabled={!registering || $model.busy} aria-invalid={$model.errors.confirm ? true : undefined} name="confirm" type="password" autocomplete="new-password" maxlength="128" aria-describedby="authConfirmError" placeholder="Ещё раз" />
            </div>
            <p class="auth-field-error" id="authConfirmError">{$model.errors.confirm ?? ""}</p>
          </div>
          <p class="auth-message" id="authMessage" role="alert" aria-live="assertive">{$model.message}</p>
          <button class="auth-submit" id="authSubmit" type="submit" disabled={$model.busy}>{registering ? "Зарегистрироваться" : "Войти"}<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 12h15m-6-6 6 6-6 6" /></svg></button>
        </form>
      </div>
    </section>
  </div>
</main>

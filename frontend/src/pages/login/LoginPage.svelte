<script lang="ts">
  import { onMount, tick } from 'svelte';
  import type { createLogin } from './model';
  import friends from '../../static/characters/smeshariki.webp';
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

  function switchTab(event: KeyboardEvent) {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const next = event.key === "End" || (event.key !== "Home" && !registering);
    model.select(next ? "register" : "login");
    (next ? registerTab : loginTab).focus();
  }

  onMount(() => {
    void model.check();
    return model.destroy;
  });

  async function submit(event: SubmitEvent) {
    event.preventDefault();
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

<main class="auth">
  <section class="auth-scene">
    <Starfall />
    <div class="auth-topbar">
      <a class="auth-brand" href="/" aria-label="Смешарики AI"><BrandMark /></a>
    </div>

    <div class="auth-layout">
      <section class="auth-card" aria-labelledby="authTitle">
        <header class="auth-card-head">
          <h1 id="authTitle">Ромашковая долина</h1>
        </header>

        <div class="auth-tabs" role="tablist" aria-label="Вход или регистрация">
          <button type="button" role="tab" id="authTabLogin" data-mode="login" aria-selected={!registering} aria-controls="authPanel" tabindex={registering ? -1 : 0} bind:this={loginTab} disabled={$model.busy} onkeydown={switchTab} onclick={() => model.select('login')}>Вход</button>
          <button type="button" role="tab" id="authTabRegister" data-mode="register" aria-selected={registering} aria-controls="authPanel" tabindex={registering ? 0 : -1} bind:this={registerTab} disabled={$model.busy} onkeydown={switchTab} onclick={() => model.select('register')}>Регистрация</button>
        </div>

        <div id="authPanel" role="tabpanel" aria-labelledby={registering ? "authTabRegister" : "authTabLogin"}>
          <form class="auth-form" id="authForm" method="post" novalidate aria-busy={$model.busy} onsubmit={submit}>
            <div class="auth-field">
              <label for="authLogin">Логин</label>
              <input id="authLogin" bind:this={loginInput} disabled={$model.busy} aria-invalid={$model.errors.login ? true : undefined} name="login" type="text" autocomplete="username" autocapitalize="none" spellcheck="false" maxlength="32" aria-describedby="authLoginError" placeholder="например, krosh" required />
              <p class="auth-field-error" id="authLoginError">{$model.errors.login ?? ""}</p>
            </div>
            <div class="auth-field">
              <label for="authPassword">Пароль</label>
              <input id="authPassword" bind:this={passwordInput} disabled={$model.busy} aria-invalid={$model.errors.password ? true : undefined} name="password" type="password" autocomplete={registering ? "new-password" : "current-password"} maxlength="128" aria-describedby="authPasswordError" placeholder={registering ? "не меньше 8 символов" : undefined} required />
              <p class="auth-field-error" id="authPasswordError">{$model.errors.password ?? ""}</p>
            </div>
            <div class="auth-field" id="authConfirmField" hidden={!registering}>
              <label for="authConfirm">Повторите пароль</label>
              <input id="authConfirm" bind:this={confirmInput} disabled={$model.busy} aria-invalid={$model.errors.confirm ? true : undefined} name="confirm" type="password" autocomplete="new-password" maxlength="128" aria-describedby="authConfirmError" />
              <p class="auth-field-error" id="authConfirmError">{$model.errors.confirm ?? ""}</p>
            </div>
            <p class="auth-message" id="authMessage" role="alert" aria-live="assertive">{$model.message}</p>
            <button class="auth-submit" id="authSubmit" type="submit" disabled={$model.busy}>{registering ? "Зарегистрироваться" : "Войти"}</button>
          </form>
        </div>
      </section>

      <figure class="auth-friends">
        <img src={friends} alt="Смешарики" width="1200" height="508" decoding="async" />
      </figure>
    </div>
  </section>
</main>

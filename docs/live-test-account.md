# A separate Windows account for live AI runs

Safety rule 9: whenever an AI chooses the actions, HeyLazzy runs in a Windows account that has
none of your own files and sign-ins. This guide sets one up. It takes about half an hour,
mostly downloads.

You need this only for `AGENT_MODEL=claude`. Scripted runs (`AGENT_MODEL=scripted`) may use
your own account, limited to Notepad and the test folder.

## 1. Create the account

1. In your normal account open **Settings → Accounts → Family & other users**.
2. **Add someone else to this PC** → *I don't have this person's sign-in information* →
   *Add a user without a Microsoft account*.
3. Name it `lazzytest`. Choose a password you use nowhere else.
4. Leave the account type on **Standard user**, not Administrator.

## 2. Hand over the code

The new account must not be able to read your files, so give it a copy without `.env`. Commit
the milestone first: only committed work is copied. In your normal account:

```powershell
cd "$HOME\Documents\heylazzy"
git bundle create C:\Users\Public\heylazzy.bundle main
```

## 3. Set up the account

Close HeyLazzy, sign out of your own account and sign in as `lazzytest`. Skip every offer to
sign in to Microsoft, OneDrive or a browser. Then:

1. Check `py -3.11 --version`, `node --version` and `git --version`. Python from the Microsoft
   Store belongs to one account only, so it is probably missing here. Install what is missing;
   Windows may ask for your administrator password.
2. In PowerShell:

```powershell
git clone C:\Users\Public\heylazzy.bundle "$HOME\Documents\heylazzy"
cd "$HOME\Documents\heylazzy"
git checkout main
Copy-Item .env.example .env
cd agent
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
cd ..\apps\desktop
npm install
```

For a newer version later: make the bundle again in your account, then run `git pull` here.

## 4. Check what the account can reach

Still signed in as `lazzytest`, try to open your own user folder, with your account name:

```powershell
Get-ChildItem "C:\Users\<your account name>"
```

This must say **Access is denied**. If it lists files, stop and fix that first.

Then open **This PC** and look at every other drive (`D:` and so on). Windows usually lets all
accounts read those. If one holds personal files, do not start live runs yet: move the files
into your own user folder, or remove access for `lazzytest` under **Properties → Security**.
Unplug USB drives, and look at `C:\Users\Public` too.

## 5. Make a test browser profile

1. Install Chrome or use Edge. In it, add a profile named exactly **HeyLazzy Test**, without
   signing in.
2. Do not log in to any website in it: no email, bank, shop or social media.
3. Put its folder name in this account's `.env` as `BROWSER_PROFILE_DIRECTORY` (see "Browser
   test profile" in the [README](../README.md)).

## 6. Add the API key, with a limit

1. In the [Claude Console](https://platform.claude.com) create a workspace for testing and set
   a low monthly **spend limit** on it, for example $5. Turn off auto-reload of credit.
2. Create an API key in that workspace and paste it into this account's `.env`:

```
ANTHROPIC_API_KEY=<your key>
AGENT_MODEL=claude
TASK_BUDGET_USD=0.50
```

The key belongs only in this file. HeyLazzy ignores a key set anywhere else.

## 7. First live run

1. Close all other programs. Start the app with `npm run dev` in `apps\desktop`.
2. The app names the Windows account and asks if it is your test account. Check that it says
   `lazzytest`, tick the box and confirm. It asks once per account.
3. Press `Ctrl+Alt+S` once: the terminal should print `stop hotkey: idle`.
4. Start small, and read every Allow question before you answer:
   - `Open Notepad and write a two-line note about Lahore.`
   - `Notepad kholo aur Urdu mein salam likho.`
   - `Open Chrome and go to wikipedia.org.`
5. Stay at the PC during a run. Stop it as soon as it does something you did not ask for.

While a task runs, screenshots of this account's screen and the element list go to Anthropic.
Nothing you would not want to send should be visible.

## When you are done

Sign out of `lazzytest`. To remove everything, delete the account in **Settings → Accounts →
Family & other users**, delete `C:\Users\Public\heylazzy.bundle`, and delete the API key in the
Console.

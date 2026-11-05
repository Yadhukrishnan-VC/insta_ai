import json
import random
import time

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC


def _username_from_href(href):
    if not href:
        return None
    path = href.split('?')[0].split('#')[0].rstrip('/')
    parts = [p for p in path.split('/') if p]
    return parts[-1] if parts else None


def _collect_values(data, users):
    if isinstance(data, dict):
        for key, value in data.items():
            if key == 'string_list_data' and isinstance(value, list):
                for item in value:
                    if not isinstance(item, dict):
                        continue
                    name = item.get('value') or _username_from_href(item.get('href'))
                    if name:
                        users.add(name)
            elif key == 'title' and isinstance(value, str) and value:
                users.add(value)
            else:
                _collect_values(value, users)
    elif isinstance(data, list):
        for item in data:
            _collect_values(item, users)


def extract_users_from_json(file_path, relationships_key):
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError) as e:
        raise ValueError(f"Error reading {file_path}: {e}")
    users = set()
    _collect_values(data, users)
    if not users:
        preview = json.dumps(data)[:300]
        raise ValueError(
            f"No users found in {file_path}. "
            f"Unexpected JSON structure: {preview}"
        )
    return users


class InstaAutomation:
    def __init__(self, base_url, username=None, password=None, tfa='no',
                 otp=None, option=None, unfollow_list=None, follow_list=None,
                 status_callback=None):
        self.base_url = base_url
        self.username_inp = username
        self.password_inp = password
        self.tfa = tfa
        self.otp = otp
        self.option = option
        self.unfollow_list = unfollow_list or []
        self.follow_list = follow_list or []
        self.status_callback = status_callback

        if not self.username_inp:
            self.user_input()
        if self.option is None:
            self.choose_options()
            self.user_option()
        self.start()
        self.login()
        time.sleep(10)
        self.start_task()

    def _status(self, msg):
        print(msg)
        if self.status_callback:
            self.status_callback(msg)

    def _wait_for_any(self, locators, timeout=10, wait_type='presence'):
        conditions = {
            'presence': EC.presence_of_element_located,
            'clickable': EC.element_to_be_clickable,
        }
        cond = conditions[wait_type]
        last_error = None
        for locator in locators:
            try:
                return WebDriverWait(self.driver, timeout).until(cond(locator))
            except Exception as e:
                last_error = e
        raise last_error

    def _click_by_text(self, text, timeout=5):
        xpaths = [
            f"//button[normalize-space(.)='{text}']",
            f"//div[@role='button'][normalize-space(.)='{text}']",
            f"//span[text()='{text}']",
        ]
        for xpath in xpaths:
            try:
                element = WebDriverWait(self.driver, timeout).until(
                    EC.element_to_be_clickable((By.XPATH, xpath))
                )
                element.click()
                return True
            except Exception:
                continue
        return False

    def _find_button_with_text(self, text, root=None, exact=False):
        scope = root if root is not None else self.driver
        candidates = scope.find_elements(
            By.XPATH, ".//button | .//div[@role='button']"
        )
        for btn in candidates:
            try:
                label = (btn.text or "").strip()
                if not btn.is_displayed() or not label:
                    continue
                if (label == text) if exact else (text in label):
                    return btn
            except Exception:
                continue
        return None

    _PROFILE_STATE_JS = """
        const url = (location.href || '').toLowerCase();
        if (['/accounts/login', '/challenge', '/emailsignup', '/accounts/suspended']
                .some(m => url.includes(m))) return 'unavailable';

        const body = document.body ? (document.body.innerText || '') : '';
        const missing = [
            "Sorry, this page isn't available",
            "Sorry, this page isn’t available",
            "The link you followed may be broken",
            "User not found",
            "Account not found",
            "Page not found",
        ];
        if (missing.some(m => body.includes(m))) return 'unavailable';

        const root = document.querySelector('header')
            || document.querySelector('main')
            || document.body;
        if (!root) return 'loading';
        for (const el of root.querySelectorAll('button, div[role="button"]')) {
            if (!el.getClientRects().length) continue;
            const text = (el.innerText || el.textContent || '').trim().toLowerCase();
            if (text.includes('following')) return 'following';
            if (text.includes('requested')) return 'requested';
            if (text === 'follow' || text.includes('follow back')) return 'follow';
        }
        return 'loading';
    """

    def _profile_state(self):
        """Return 'following', 'follow', 'unavailable' or 'loading' in one round-trip."""
        try:
            return self.driver.execute_script(self._PROFILE_STATE_JS)
        except Exception:
            return 'loading'

    def _find_profile_action_button(self, state):
        """Return the profile's Following button or Follow/Follow Back button."""
        try:
            return self.driver.execute_script(
                """
                const want = arguments[0];
                const root = document.querySelector('header')
                    || document.querySelector('main')
                    || document.body;
                if (!root) return null;
                for (const el of root.querySelectorAll('button, div[role="button"]')) {
                    if (!el.getClientRects().length) continue;
                    const text = (el.innerText || el.textContent || '').trim().toLowerCase();
                    if (want === 'following' && text.includes('following')) return el;
                    if (want === 'follow' && (text === 'follow'
                        || text.includes('follow back'))) return el;
                }
                return null;
                """,
                state,
            )
        except Exception:
            return None

    def _profile_header(self):
        for header in self.driver.find_elements(By.TAG_NAME, 'header'):
            try:
                if header.is_displayed():
                    return header
            except Exception:
                continue
        return self.driver

    def _visible_dialog(self):
        dialogs = []
        for dialog in self.driver.find_elements(By.XPATH, "//div[@role='dialog']"):
            try:
                if dialog.is_displayed():
                    dialogs.append(dialog)
            except Exception:
                continue
        return dialogs[-1] if dialogs else None

    def _js_click(self, element):
        try:
            element.click()
        except Exception:
            self.driver.execute_script("arguments[0].click();", element)

    def _click_dialog_button(self, text, timeout=8):
        deadline = time.time() + timeout
        while time.time() < deadline:
            dialog = self._visible_dialog()
            scope = dialog if dialog is not None else self.driver
            button = self._find_button_with_text(text, root=scope, exact=True)
            if button:
                self._js_click(button)
                return True
            time.sleep(0.3)
        return False

    def _wait_for_unfollowed_state(self, timeout=10):
        """Return True once the header swaps 'Following' for 'Follow'."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            state = self._profile_state()
            if state == 'follow':
                return True
            if state == 'unavailable':
                return False
            time.sleep(0.3)
        return False

    def _is_action_blocked(self):
        xpath = (
            "//*[contains(text(), 'Try Again Later') or "
            "contains(text(), 'Action Blocked') or "
            "contains(text(), 'We limit how often') or "
            "contains(text(), 'temporarily blocked')]"
        )
        try:
            return any(el.is_displayed() for el in self.driver.find_elements(By.XPATH, xpath))
        except Exception:
            return False

    def _dismiss_dialogs(self):
        # A single immediate lookup; no per-text waits (that was very slow).
        xpath = (
            "//button[normalize-space(.)='Not Now' or normalize-space(.)='Not now' "
            "or normalize-space(.)='Skip' or normalize-space(.)='Close'] | "
            "//div[@role='button'][normalize-space(.)='Not Now' "
            "or normalize-space(.)='Not now' or normalize-space(.)='Skip' "
            "or normalize-space(.)='Close']"
        )
        try:
            for button in self.driver.find_elements(By.XPATH, xpath):
                try:
                    if button.is_displayed():
                        self._js_click(button)
                        break
                except Exception:
                    continue
        except Exception:
            pass

    def _profile_unavailable(self):
        """True when the current page is not a usable profile (missing/login wall)."""
        return self._profile_state() == 'unavailable'

    def _open_profile(self, usr, timeout=12):
        """Open a profile and return its header state.

        Returns 'following', 'follow', 'unavailable' or 'loading'.
        """
        url = f'{self.base_url}{usr}'
        print("user profile url ::: ", url)
        try:
            self.driver.get(url)
        except Exception as e:
            print(f"Could not open {usr}: {e}")
            return 'unavailable'

        deadline = time.time() + timeout
        state = 'loading'
        while time.time() < deadline:
            state = self._profile_state()
            if state != 'loading':
                break
            time.sleep(0.25)

        if state == 'unavailable':
            print(f"Profile not available for {usr}; skipping.")
            return state

        self._dismiss_dialogs()
        return state

    def user_input(self):
        username_inp = input("Enter Username: ")
        password_inp = input("Enter Password: ")
        tfa = input("Is Two Factor Authentication enabled: (yes/no) ")

        if tfa == "yes":
            print("Please enter the OTP in the browser...")
        elif tfa != "no":
            print("Please enter 'yes'/'no' ")
            exit()
        self.username_inp = username_inp
        self.password_inp = password_inp
        self.tfa = tfa

    def choose_options(self):
        print("#######~~~Options~~~#########")
        print("1) Unfollow all users who doesn't follow back")
        print("2) Unfollow the users who doesn't follow back except celebrities")
        print("3) Follow back the users who follow you")
        print("4) Unfollow users in given list")
        print("5) Follow users in given list")

        option = int(input("Please select an option: [1-5] "))

        if option not in range(1, 6):
            print("Please select a valid option.")
            exit()
        self.option = option

    def user_option(self):
        if self.option in (1, 2):
            following_path = input("Please provide the path to following.json: ")
            followers_path = input("Please provide the path to followers.json: ")
            following = extract_users_from_json(following_path, "relationships_following")
            followers = extract_users_from_json(followers_path, "relationships_followers")
            self.unfollow_list = sorted(following - followers)
            print(f"Found {len(self.unfollow_list)} users who don't follow back.")

        elif self.option == 3:
            followers_path = input("Please provide the path to followers.json: ")
            followers = extract_users_from_json(followers_path, "relationships_followers")
            self.follow_list = sorted(followers)
            print(f"Found {len(self.follow_list)} users to follow back.")

        elif self.option == 4:
            unfollow_list = input("Please provide the users list for unfollow (comma-separated): ")
            self.unfollow_list = [u.strip() for u in unfollow_list.split(',') if u.strip()]

        elif self.option == 5:
            follow_list = input("Please provide the users list for follow (comma-separated): ")
            self.follow_list = [u.strip() for u in follow_list.split(',') if u.strip()]

    def start(self):
        # Keep the default (normal) page-load strategy so the login/2FA flow
        # gets the full time it needs to render.
        self.driver = webdriver.Chrome()
        self.driver.get(self.base_url)

        if self.tfa == "yes":
            time.sleep(5)  # Allowing time for TFA if required
        print("Starting........")
        self._status("Browser opened, navigating to Instagram...")

    def login(self):
        self._status("Waiting for login page to load...")
        try:
            # Wait for any overlay (cookie consent, modal) to close if it exists
            WebDriverWait(self.driver, 40).until(
                EC.invisibility_of_element_located((By.XPATH, "//div[@role='dialog']"))  # Dialog boxes (e.g., modals)
            )
            print("No modal detected, or modal closed.")

            # Try updated login field locators first, then the legacy ones
            print("Waiting for username field...")
            username = self._wait_for_any([
                (By.NAME, 'username'),
                (By.NAME, 'email'),
            ], timeout=10, wait_type='presence')
            print("Username field found.")

            print("Waiting for password field...")
            password = self._wait_for_any([
                (By.NAME, 'password'),
                (By.NAME, 'pass'),
            ], timeout=10, wait_type='presence')
            print("Password field found.")

            # Enter credentials
            username.send_keys(self.username_inp)
            password.send_keys(self.password_inp)

            # Wait for the login button to be clickable
            print("Waiting for login button...")
            login_button = self._wait_for_any([
                (By.XPATH, "//button[contains(., 'Log in') or contains(., 'Log In')]"),
                (By.XPATH, "//div[@role='button'][contains(., 'Log in') or contains(., 'Log In')]"),
            ], timeout=10, wait_type='clickable')
            print("Login button found.")
            login_button.click()
            print("Clicked login button.")
            self._status("Submitted credentials...")

            self._confirm_login()

        except Exception as e:
            print(f"Error during login: {e}")
            import traceback
            traceback.print_exc()
            self._status(f"Login failed: {e}")
            raise

    def _is_logged_in(self):
        url = self.driver.current_url or ''
        if 'accounts/login' in url or 'challenge' in url or 'twofactor' in url:
            return False
        # Never treat the session as logged in while the 2FA/OTP step is
        # still on screen - the user (or auto-fill) needs time to enter it.
        try:
            if self.driver.find_elements(By.NAME, 'verificationCode'):
                return False
        except Exception:
            pass
        try:
            self.driver.find_element(By.NAME, 'username')
            return False  # Still showing the login form
        except Exception:
            return True

    def _confirm_login(self, timeout=240):
        self._status("Waiting for login to complete...")
        deadline = time.time() + timeout
        otp_prompted = False
        while time.time() < deadline:
            if self._is_logged_in():
                self._status("Login confirmed.")
                self._dismiss_dialogs()
                return

            if not otp_prompted:
                try:
                    if self.driver.find_elements(By.NAME, 'verificationCode'):
                        otp_prompted = True
                        self._status("2FA required - enter the code in the browser...")
                        print("Please enter the OTP in the browser...")
                        if self.otp:
                            try:
                                self._status("Entering OTP automatically...")
                                otp_field = self.driver.find_element(By.NAME, 'verificationCode')
                                otp_field.send_keys(self.otp)
                                confirm_button = WebDriverWait(self.driver, 10).until(
                                    EC.element_to_be_clickable((By.XPATH, "//button[contains(text(), 'Confirm')]"))
                                )
                                confirm_button.click()
                                print("OTP submitted.")
                                self._status("OTP submitted.")
                            except Exception as e:
                                print(f"Error entering OTP: {e}")
                                self._status("Could not auto-fill OTP, please enter it in the browser.")
                except Exception:
                    pass
            time.sleep(2)

        raise RuntimeError(
            "Instagram login was not confirmed. If 2FA is enabled, enter the code in the "
            "browser window when the script asks; the script waits for you. "
            "Otherwise, check your credentials."
        )

    def _wait_for_authenticated(self, timeout=60):
        """Wait until the logged-in Instagram UI is ready before doing actions."""
        indicators = (
            "svg[aria-label='Home']",
            "a[href='/direct/inbox/']",
            "a[href^='/explore/']",
        )
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self._is_logged_in():
                for selector in indicators:
                    try:
                        elements = self.driver.find_elements(By.CSS_SELECTOR, selector)
                    except Exception:
                        continue
                    if any(el.is_displayed() for el in elements):
                        return True
            time.sleep(0.5)
        return False

    def start_task(self):
        print("Starting task........")
        self._status("Starting task...")
        if not self._wait_for_authenticated(timeout=60):
            self._status("Login was not confirmed; aborting task.")
            print("Not authenticated after login; aborting task.")
            return
        self._dismiss_dialogs()
        if self.option in (1, 2, 4) and self.unfollow_list:
            self.unfollow_users_from_list(self.unfollow_list)
        elif self.option in (3, 5) and self.follow_list:
            self.follow_users_from_list(self.follow_list)
        else:
            self._status("No users to process for the selected option.")
        self._status("Task completed.")

    def unfollow_users_from_list(self, unfollow_list):
        except_list = []
        for i, usr in enumerate(unfollow_list, start=1):
            if usr.startswith("__deleted__"):
                print(f"Skipping deleted user: {usr}")
                continue
            self._status(f"Unfollowing ({i}/{len(unfollow_list)}): {usr}")
            try:
                state = self._open_profile(usr)
                if state == 'unavailable':
                    continue

                if self._is_action_blocked():
                    print("Instagram is temporarily blocking actions; stopping here.")
                    self._status("Action blocked by Instagram - stopping to avoid a longer ban.")
                    except_list.extend(unfollow_list[i - 1:])
                    break

                # 'follow' means a Follow/Follow Back button is present, so this
                # user is not being followed and there is nothing to unfollow.
                if state == 'follow':
                    print(f"Follow button present for {usr}; skipping.")
                    continue
                if state == 'requested':
                    print(f"Follow request already pending for {usr}; skipping.")
                    continue
                if state != 'following':
                    print(f"Profile button never appeared for {usr}; skipping.")
                    except_list.append(usr)
                    continue

                button = self._find_profile_action_button('following')
                if not button:
                    print(f"Could not find the 'Following' button for {usr}; skipping.")
                    except_list.append(usr)
                    continue

                self._js_click(button)

                # Clicking "Following" opens a dialog that holds the "Unfollow" option.
                if not self._click_dialog_button("Unfollow", timeout=8):
                    except_list.append(usr)
                    print(f"No 'Unfollow' option found for {usr}.")
                    continue

                # Some flows show a second confirmation dialog.
                time.sleep(1)
                dialog = self._visible_dialog()
                if dialog is not None and "Unfollow" in (dialog.text or ""):
                    self._click_dialog_button("Unfollow", timeout=3)

                # Only report success if the button really switched away from "Following".
                if self._wait_for_unfollowed_state(timeout=10):
                    print(f"Unfollowed user: {usr}")
                else:
                    if self._is_action_blocked():
                        print("Instagram is temporarily blocking actions; stopping here.")
                        self._status("Action blocked by Instagram - stopping to avoid a longer ban.")
                        except_list.extend(unfollow_list[i - 1:])
                        break
                    print(f"Unfollow did not take effect for {usr}.")
                    except_list.append(usr)

                # Human-like pause so the unfollow request actually completes.
                time.sleep(random.uniform(4, 8))
            except Exception as e:
                print(f"Error unfollowing {usr}: {e}")
                except_list.append(usr)
        print("Some exceptions occurred for users >>>", except_list)

    def follow_users_from_list(self, follow_list):
        except_list = []
        for i, usr in enumerate(follow_list, start=1):
            self._status(f"Following ({i}/{len(follow_list)}): {usr}")
            try:
                state = self._open_profile(usr)
                if state == 'unavailable':
                    continue
                if state in ('following', 'requested'):
                    print(f"Already following or requested {usr}; skipping.")
                    continue
                if state != 'follow':
                    print(f"Profile button never appeared for {usr}; skipping.")
                    except_list.append(usr)
                    continue
                button = self._find_profile_action_button('follow')
                if not button:
                    print(f"Could not find the 'Follow' button for {usr}; skipping.")
                    except_list.append(usr)
                    continue
                self._js_click(button)
                print(f"Followed user: {usr}")
                time.sleep(random.uniform(3, 6))
            except Exception as e:
                print(f"Error following {usr}: {e}")
                except_list.append(usr)
        print("Some exceptions occurred for users >>>", except_list)

    def close(self):
        self.driver.quit()


if __name__ == "__main__":
    BASE_URL = 'https://www.instagram.com/'
    automation = InstaAutomation(BASE_URL)
    automation.close()

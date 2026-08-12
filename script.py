import json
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

    def _find_button_with_text(self, text):
        candidates = self.driver.find_elements(By.TAG_NAME, 'button')
        for btn in candidates:
            try:
                if btn.is_displayed() and text in btn.text:
                    return btn
            except Exception:
                continue
        return None

    def _dismiss_dialogs(self):
        for text in ("Not Now", "Not now", "Skip", "Close"):
            try:
                self._click_by_text(text, timeout=2)
            except Exception:
                pass

    def _open_profile(self, usr):
        print("user profile url ::: ", f'{self.base_url}{usr}')
        self.driver.get(f'{self.base_url}{usr}')
        WebDriverWait(self.driver, 15).until(
            EC.presence_of_element_located((By.TAG_NAME, 'body'))
        )
        self._dismiss_dialogs()
        time.sleep(1)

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

    def start_task(self):
        print("Starting task........")
        self._status("Starting task...")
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
            self._status(f"Unfollowing ({i}/{len(unfollow_list)}): {usr}")
            try:
                self._open_profile(usr)
                button = self._find_button_with_text("Following")
                if not button:
                    print(f"No 'Following' button for {usr} (maybe already unfollowed).")
                    continue
                button.click()
                # First click opens the menu/confirm dialog containing "Unfollow"
                if not self._click_by_text("Unfollow"):
                    except_list.append(usr)
                    print(f"No 'Unfollow' option found for {usr}.")
                    continue
                # Some flows show a second confirmation dialog; try it non-fatally
                self._click_by_text("Unfollow", timeout=3)
                print(f"Unfollowed user: {usr}")
                time.sleep(2)
            except Exception as e:
                print(f"Error unfollowing {usr}: {e}")
                except_list.append(usr)
        print("Some exceptions occurred for users >>>", except_list)

    def follow_users_from_list(self, follow_list):
        except_list = []
        for i, usr in enumerate(follow_list, start=1):
            self._status(f"Following ({i}/{len(follow_list)}): {usr}")
            try:
                self._open_profile(usr)
                button = self._find_button_with_text("Follow")
                if not button:
                    print(f"No 'Follow' button for {usr} (maybe already following).")
                    continue
                button.click()
                print(f"Followed user: {usr}")
                time.sleep(2)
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

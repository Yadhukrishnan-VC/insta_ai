import json
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
import time

class InstaAutomation:
    def __init__(self, base_url):
        self.base_url = base_url
        self.user_input()
        self.choose_options()
        self.user_option()
        self.start()
        self.login()
        self.start_task()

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

        if option not in range(1,6):
            print("Please select a valid option.")
            exit()
        self.option = option

    def extract_users_from_json(self, file_path, relationships_key):
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            users = set()
            for entry in data.get(relationships_key, []):
                for item in entry.get('string_list_data', []):
                    value = item.get('value')
                    if value:
                        users.add(value)
            return users
        except (FileNotFoundError, json.JSONDecodeError, KeyError) as e:
            print(f"Error reading {file_path}: {e}")
            exit()

    def user_option(self):
        # TO-DO : code for all options
        if self.option == 1 or self.option == 2:
            following_path = input("Please provide the path to following.json: ")
            followers_path = input("Please provide the path to followers.json: ")
            following = self.extract_users_from_json(following_path, "relationships_following")
            followers = self.extract_users_from_json(followers_path, "relationships_followers")
            self.unfollow_list = sorted(following - followers)
            print(f"Found {len(self.unfollow_list)} users who don't follow back.")

        elif self.option == 4:
            # unfollow_list = input("Please provide the users list for unfollow (comma-separated): ")
            # self.unfollow_list = list(map(str.strip, unfollow_list.split(',')))
            self.unfollow_list = []


        elif self.option == 5:
            follow_list = input("Please provide the users list for unfollow (comma-separated): ")
            self.follow_list = list(map(str.strip, follow_list.split(',')))

    def start(self):
        self.driver = webdriver.Chrome()
        self.driver.get(self.base_url)

        if self.tfa == "yes":
            time.sleep(5)  # Allowing time for TFA if required
        print("Starting........")

    def login(self):
        print("Waiting for login page to load...")
        try:
            # Wait for any overlay (cookie consent, modal) to close if it exists
            WebDriverWait(self.driver, 40).until(
                EC.invisibility_of_element_located((By.XPATH, "//div[@role='dialog']"))  # Dialog boxes (e.g., modals)
            )
            print("No modal detected, or modal closed.")
            
            # Try finding the username field using the updated locators
            print("Waiting for username field...")
            # import pdb
            # pdb.set_trace()
            username = WebDriverWait(self.driver, 10).until(EC.presence_of_element_located((By.NAME, 'email')))
            if not username:
                username = WebDriverWait(self.driver, 10).until(
                    EC.presence_of_element_located((By.NAME, 'username'))  # Updated to 'username'
                )
            
            print("Username field found.")
            
            # Wait for password field using the updated locator
            password = WebDriverWait(self.driver, 10).until(EC.presence_of_element_located((By.NAME, 'pass')))
            if not password:
                password = WebDriverWait(self.driver, 10).until(EC.presence_of_element_located((By.NAME, 'password')))

            
            print("Password field found.")

            # Enter credentials
            username.send_keys(self.username_inp)
            password.send_keys(self.password_inp)

            # Wait for the login button to be clickable
            print("Waiting for login button...")
            login_button = WebDriverWait(self.driver, 10).until(EC.element_to_be_clickable((By.XPATH, "//span[contains(text(), 'Log in')]")))

            
            print("Login button found.")
            login_button.click()
            print("Clicked login button.")
            
            time.sleep(50)


        except Exception as e:
            print(f"Error during login: {e}")
            import traceback
            traceback.print_exc()
            exit()


    def start_task(self):
        print("Starting task........")
        time.sleep(50)
        if self.option in (1, 2, 4) and self.unfollow_list:
            self.unfollow_users_from_list(self.unfollow_list)
        elif self.option == 5 and self.follow_list:
            self.follow_users_from_list(self.follow_list)

    def unfollow_users_from_list(self, unfollow_list):
        except_list = []
        for usr in unfollow_list:
            print("user profile url ::: ", f'{self.base_url}{usr}')
            self.driver.get(f'{self.base_url}{usr}')
            time.sleep(2)

            # Wait for the body tag to load completely
            WebDriverWait(self.driver, 10).until(
                EC.presence_of_element_located((By.TAG_NAME, 'body'))
            )

            buttons = self.driver.find_elements(By.TAG_NAME, 'button')
            for button in buttons:
                try:
                    if 'Following' in button.text:
                        button.click()
                        unfollow_span = WebDriverWait(self.driver, 10).until(
                            EC.element_to_be_clickable((By.XPATH, "//span[text()='Unfollow']"))
                        )
                        unfollow_span.click()
                        print(f"Clicked 'Unfollow' button for user: {usr}")
                except Exception as e:
                    print("Error:::", e)
                    except_list.append(usr)
                    pass
        print("Some exceptions occurred for users >>>", except_list)

    def follow_users_from_list(self, follow_list):
        except_list = []
        for usr in follow_list:
            print("user profile url ::: ", f'{self.base_url}{usr}')
            self.driver.get(f'{self.base_url}{usr}')
            time.sleep(2)

            # Wait for the body tag to load completely
            WebDriverWait(self.driver, 10).until(
                EC.presence_of_element_located((By.TAG_NAME, 'body'))
            )

            buttons = self.driver.find_elements(By.TAG_NAME, 'button')
            for button in buttons:
                try:
                    if 'Follow' in button.text:
                        button.click()
                        print(f"Clicked 'Follow' button for user: {usr}")
                except Exception as e:
                    print("Error:::", e)
                    except_list.append(usr)
                    pass
        print("Some exceptions occurred for users >>>", except_list)

    def close(self):
        self.driver.quit()

if __name__ == "__main__":
    BASE_URL = 'https://www.instagram.com/'
    automation = InstaAutomation(BASE_URL)
    automation.close()

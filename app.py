import undetected_chromedriver as uc
from flask import Flask, request, jsonify
import time
import logging
import zipfile
from bs4 import BeautifulSoup
from numpy import random
from selenium.common import WebDriverException, TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# =========================
# Logging setup
# =========================
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

app = Flask(__name__)
scraper = None


# =========================
# Proxy Extension Builder
# =========================
def create_proxy_extension(proxy_host, proxy_port, proxy_user, proxy_pass, plugin_path="proxy_auth_plugin.zip"):
    """Create Chrome extension to handle proxy authentication"""
    manifest_json = """
    {
        "version": "1.0.0",
        "manifest_version": 2,
        "name": "Chrome Proxy",
        "permissions": [
            "proxy", "tabs", "unlimitedStorage", "storage",
            "<all_urls>", "webRequest", "webRequestBlocking"
        ],
        "background": { "scripts": ["background.js"] }
    }
    """

    background_js = f"""
    var config = {{
        mode: "fixed_servers",
        rules: {{
          singleProxy: {{
            scheme: "http",
            host: "{proxy_host}",
            port: parseInt({proxy_port})
          }},
          bypassList: ["localhost"]
        }}
      }};
    chrome.proxy.settings.set({{value: config, scope: "regular"}}, function() {{}});
    function callbackFn(details) {{
        return {{
            authCredentials: {{
                username: "{proxy_user}",
                password: "{proxy_pass}"
            }}
        }};
    }}
    chrome.webRequest.onAuthRequired.addListener(
        callbackFn,
        {urls: ["<all_urls>"]},
        ['blocking']
    );
    """
    with zipfile.ZipFile(plugin_path, "w") as zp:
        zp.writestr("manifest.json", manifest_json)
        zp.writestr("background.js", background_js)

    return plugin_path


# =========================
# Selenium Scraper Class
# =========================
class AirCanadaSeleniumScraper:
    def __init__(self, headless=False, proxy=None):
        self.driver = None
        self.headless = headless
        self.proxy = proxy
        self.setup_driver()

    def setup_driver(self):
        try:
            options = uc.ChromeOptions()

            if self.headless:
                options.add_argument('--headless=new')

            # Chrome stability options
            options.add_argument('--no-sandbox')
            options.add_argument('--disable-dev-shm-usage')
            options.add_argument('--disable-blink-features=AutomationControlled')
            options.add_argument('--disable-gpu')
            options.add_argument('--disable-software-rasterizer')
            options.add_argument('--disable-background-timer-throttling')
            options.add_argument('--disable-backgrounding-occluded-windows')
            options.add_argument('--disable-renderer-backgrounding')
            options.add_argument('--disable-features=TranslateUI')
            options.add_argument('--disable-ipc-flooding-protection')

            options.add_argument(
                "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            )

            if self.proxy:
                try:
                    parts = self.proxy.split(":")
                    proxy_host = parts[0]
                    proxy_port = parts[1]
                    proxy_user = parts[2]
                    proxy_pass = ":".join(parts[3:])
                    plugin_file = create_proxy_extension(proxy_host, proxy_port, proxy_user, proxy_pass)
                    options.add_extension(plugin_file)
                    logger.info("Proxy with authentication added successfully")
                except Exception as e:
                    logger.error(f"Invalid proxy format or error adding proxy: {str(e)}")

            window_sizes = [
                '--window-size=1920,1080',
                '--window-size=1366,768',
                '--window-size=1440,900',
                '--window-size=1536,864'
            ]
            options.add_argument(random.choice(window_sizes))

            # Try to create driver with better error handling
            try:
                self.driver = uc.Chrome(options=options, version_main=None)
                logger.info("Chrome driver initialized successfully")
            except Exception as e:
                logger.error(f"First attempt failed: {e}")
                # Retry without version_main
                self.driver = uc.Chrome(options=options)
                logger.info("Chrome driver initialized on retry")

            self.driver.execute_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")

        except Exception as e:
            logger.error(f"Error setting up Chrome driver: {str(e)}")
            raise

    def get_random_delay(self, min_delay=3, max_delay=8):
        return random.uniform(min_delay, max_delay)

    def visit_homepage_first(self):
        try:
            logger.info("Visiting homepage to establish session...")
            self.driver.get("https://www.aircanada.com/")
            time.sleep(random.uniform(2, 5))

            self.driver.execute_script("window.scrollTo(0, Math.floor(Math.random() * 500));")
            time.sleep(random.uniform(1, 3))

            logger.info("Successfully visited homepage")
            return True
        except Exception as e:
            logger.error(f"Error visiting homepage: {str(e)}")
            return False

    def fetch_tracking_data(self, awb_number, max_retries=3):
        """Fetch tracking data using Selenium"""
        tracking_url = f"https://www.aircanada.com/cargo/tracking?awbnb={awb_number}"

        for attempt in range(max_retries):
            try:
                logger.info(f"Attempt {attempt + 1} for AWB: {awb_number}")

                if attempt == 0:
                    self.visit_homepage_first()

                logger.info(f"Navigating to: {tracking_url}")
                self.driver.get(tracking_url)

                # Wait for page to load
                wait = WebDriverWait(self.driver, 20)

                # Wait for body to be present
                wait.until(EC.presence_of_element_located((By.TAG_NAME, "body")))
                logger.info("Page body loaded")

                # Additional wait for content to load
                time.sleep(random.uniform(5, 8))

                # Try to wait for booking summary
                try:
                    wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, ".booking-summary")))
                    logger.info("Booking summary found")
                except TimeoutException:
                    logger.warning("Booking summary not found, continuing anyway")

                # Explicitly wait for dynamic route or event elements
                try:
                    wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, ".segment-item, .m-expanded-panel")))
                    logger.info("Dynamic route/event elements detected")
                except TimeoutException:
                    logger.info("Route/event elements not yet visible; scrolling and retrying wait")
                    try:
                        self.driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
                    except Exception:
                        pass
                    time.sleep(random.uniform(2, 4))
                    try:
                        WebDriverWait(self.driver, 10).until(
                            EC.presence_of_element_located((By.CSS_SELECTOR, ".segment-item, .m-expanded-panel"))
                        )
                        logger.info("Dynamic elements appeared after retry")
                    except TimeoutException:
                        logger.warning("Dynamic elements still missing; proceeding with current page source")

                # Additional wait for dynamic content
                time.sleep(3)

                page_source = self.driver.page_source
                logger.info(f"Page source length: {len(page_source)}")

                if any(indicator in page_source.lower() for indicator in [
                    'access denied', 'blocked', 'cloudflare', 'bot detected',
                    'security check', 'please wait', 'checking your browser'
                ]):
                    logger.warning(f"Possible bot detection for AWB: {awb_number}")
                    if attempt < max_retries - 1:
                        delay = self.get_random_delay(10, 20)
                        logger.info(f"Waiting {delay:.2f} seconds before retry...")
                        time.sleep(delay)
                        continue

                logger.info(f"Successfully fetched data for AWB: {awb_number}")
                return page_source

            except TimeoutException:
                logger.warning(f"Timeout for AWB: {awb_number}, attempt {attempt + 1}")
                if attempt < max_retries - 1:
                    delay = self.get_random_delay(8, 15)
                    time.sleep(delay)
                    continue

            except WebDriverException as e:
                logger.error(f"WebDriver exception for AWB {awb_number}: {str(e)}")
                if attempt < max_retries - 1:
                    delay = self.get_random_delay(5, 12)
                    time.sleep(delay)
                    continue

        return None

def parse_html_to_tracking_data(html_content, awb_number, driver):
    """Parse Air Canada tracking HTML into structured JSON (routes from driver, events from HTML)"""
    soup = BeautifulSoup(html_content, "html.parser")

    tracking_data = {
        "refNum": str(awb_number).replace("014-", ""),
        "refType": "AWB",
        "origin": None,
        "destination": None,
        "additionalInfo": {"totalPieces": None, "totalWeight": None, "currentStatus": None},
        "shipments": [{"events": [], "routes": []}],
        "logs": None,
    }

    # -------------------------
    # Routes Parsing (from Selenium driver)
    # -------------------------
    routes = []
    try:
        segment_items = driver.find_elements(By.XPATH, "//div[contains(@class,'segment-item')]")
        logger.info(f"Found {len(segment_items)} segment items for routes")

        for route_index, segment in enumerate(segment_items):
            details = {}
            items = segment.find_elements(By.XPATH, ".//li")
            for li in items:
                text = li.text.strip()
                if ":" in text:
                    key, val = text.split(":", 1)
                    details[key.strip().lower()] = val.strip()

            route_text = details.get("route")
            if not route_text:
                continue

            left, right = route_text.split(" to ", 1) if " to " in route_text else (route_text, "")

            def extract_city_code(txt):
                if "(" in txt and ")" in txt:
                    return txt.rsplit(" (", 1)[0].strip(), txt.split("(")[1].split(")")[0].strip()
                return txt, None

            origin_city, origin_code = extract_city_code(left.strip())
            dest_city, dest_code = extract_city_code(right.strip())

            routes.append({
                "origin": origin_code,
                "destination": dest_code,
                "routeIndex": route_index,
                "date": details.get("departure"),
                "flightNum": details.get("flight"),
                "transportMode": "AIR",
                "additionalInfo": {
                    "origin": origin_city,
                    "destination": dest_city,
                },
            })
    except Exception as e:
        logger.error(f"Error extracting routes from driver: {e}")

    # Ensure stable order by routeIndex
    routes.sort(key=lambda r: r.get("routeIndex", 0))

    if routes:
        tracking_data["origin"] = routes[0].get("origin")
        tracking_data["destination"] = routes[-1].get("destination")

    # -------------------------
    # Events Parsing (from HTML/BeautifulSoup)
    # -------------------------
    events = []
    try:
        event_rows = soup.select(".m-expanded-panel")
        logger.info(f"Found {len(event_rows)} event rows")

        for event_index, row in enumerate(event_rows):
            try:
                event_info = {}

                # Grab all key-value like fields
                for el in row.find_all(["div", "span", "p"]):
                    txt = el.get_text(strip=True)
                    if ":" in txt:
                        k, v = txt.split(":", 1)
                        event_info[k.strip().lower()] = v.strip()

                # Extract fields
                location = event_info.get("location")
                status = event_info.get("status")
                date = event_info.get("date")
                time_ = event_info.get("time")

                event_datetime = None
                if date:
                    parts = date.split()
                    if len(parts) == 3:
                        day, mon, year = parts
                        month_mapping = {
                            "Jan": "01", "Feb": "02", "Mar": "03", "Apr": "04", "May": "05", "Jun": "06", "Jul": "07",
                            "Aug": "08", "Sep": "09", "Oct": "10", "Nov": "11", "Dec": "12"
                        }
                        mon_num = month_mapping.get(mon[:3], "01")
                        day = day.zfill(2)
                        event_date = f"{year}-{mon_num}-{day}"
                        event_datetime = f"{event_date}T{time_}:00" if time_ else f"{event_date}T00:00:00"

                events.append({
                    "eventCode": None,
                    "eventDate": event_datetime,
                    "location": location,
                    "additionalInfo": event_info,
                    "eventIndex": event_index
                })
            except Exception as inner_e:
                logger.error(f"Error parsing event row {event_index}: {inner_e}")
    except Exception as e:
        logger.error(f"Error extracting events from HTML: {e}")

    # Ensure stable order by eventIndex; if datetime present, keep original order but could sort by date if desired
    events.sort(key=lambda e: e.get("eventIndex", 0))

    tracking_data["shipments"][0]["routes"] = routes
    tracking_data["shipments"][0]["events"] = events

    return tracking_data


# =========================
# API Endpoints
# =========================
@app.route('/track/<awb_number>')
def track_awb_path(awb_number):
    return track_awb_common(awb_number)


@app.route('/track')
def track_awb_query():
    awb_number = request.args.get('awb')
    if not awb_number:
        return jsonify({'success': False, 'error': 'AWB number required (?awb=number)'}), 400
    return track_awb_common(awb_number)


def track_awb_common(awb_number):
    global scraper
    awb_number = str(awb_number).strip()
    if not awb_number.startswith("014-"):
        awb_number = "014-" + awb_number

    try:
        if scraper is None:
            scraper = AirCanadaSeleniumScraper(headless=False)  # headless=True to hide browser

        html_content = scraper.fetch_tracking_data(awb_number)
        if not html_content:
            return jsonify({'success': False, 'error': 'Failed to fetch data', 'awb': awb_number}), 500

        tracking_data = parse_html_to_tracking_data(html_content, awb_number, scraper.driver)

        # Stabilize final structure ordering by sorting keys where appropriate
        # Ensure shipments contains routes then events in given order
        tracking_data["shipments"][0]["routes"] = sorted(
            tracking_data["shipments"][0]["routes"], key=lambda r: r.get("routeIndex", 0)
        )
        tracking_data["shipments"][0]["events"] = sorted(
            tracking_data["shipments"][0]["events"], key=lambda e: e.get("eventIndex", 0)
        )

        return jsonify({
            'success': True,
            'awb': awb_number,
            'data': tracking_data,
            'timestamp': time.strftime("%Y-%m-%d %H:%M:%S")
        })

    except Exception as e:
        logger.error(f"API error: {e}")
        return jsonify({'success': False, 'error': str(e), 'awb': awb_number}), 500


@app.route('/health')
def health_check():
    return jsonify({
        'status': 'healthy',
        'scraper_initialized': scraper is not None,
        'timestamp': time.strftime("%Y-%m-%d %H:%M:%S")
    })


# =========================
# Main
# =========================
if __name__ == "__main__":
    logger.info("🚀 Starting Air Canada Cargo Tracking API ...")
    logger.info("   GET http://localhost:5000/track/37120904")
    logger.info("   GET http://localhost:5000/track?awb=37120904")
    logger.info("   GET http://localhost:5000/health")
    app.run(host='0.0.0.0', port=5000, debug=False)
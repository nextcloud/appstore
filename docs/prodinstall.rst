Store Production Installation
=============================

.. warning::

    We no longer provide support (including enterprise support) for self-hosting the app store, nor maintain this part of the documentation.
    As our code is open-source, you are welcome to reuse this part if you find a way to make it work, but such usage of the app store is at your own risk.

There are two ways to install the store, both are mutually exclusive (means: don't mix and match). If you are looking for a development setup, proceed to :doc:`devinstall`, otherwise continue.

.. note:: This guide will use Ubuntu 22.04, Apache and PostgreSQL to set up the app store. You can of course also use different distributions and web-servers, however we will not be able to support you.

Installing Packages
-------------------
First you want to switch your machine to an up to date Node.js (16) and NPM (8) versions::

    cd ~
    curl -sL https://deb.nodesource.com/setup_18.x | sudo bash -
    sudo apt -y install nodejs -y


Then install the following libraries::

    sudo apt-get update
    sudo apt-get install python3-venv python3-pip python3-wheel build-essential git libpq-dev gettext


Database Setup
--------------
Then install the database::

    sudo apt-get install postgresql

configure it::

    echo "listen_address = '127.0.0.1'" | sudo tee -a /etc/postgresql/14/main/pg_ident.conf
    sudo systemctl restart postgresql.service

and create a user and database::

    sudo -s
    su - postgres
    psql
    CREATE USER nextcloudappstore WITH PASSWORD 'password';
    CREATE DATABASE nextcloudappstore OWNER nextcloudappstore;
    \q
    exit
    exit

.. note:: Use your own password instead of the password example!

App Store Setup
---------------
Before you begin to set up the App Store, make sure that your locales are set up correctly. You can fix your locales by running::

    export LC_ALL="en_US.UTF-8"
    export LC_CTYPE="en_US.UTF-8"
    sudo dpkg-reconfigure locales

Afterwards change into your preferred target folder, clone the repository using git and change into it::

    cd /path/to/target
    git clone https://github.com/nextcloud/appstore.git
    cd appstore

Afterwards set up a new virtual environment by running the following command::

    python3 -m venv venv

This will create a local virtual environment in the **venv** folder. You only need to do this once in the beginning.

Then activate it::

    source venv/bin/activate

.. note:: The above command changes your shell settings for the current session only, so once you launch a new terminal you need to run the command again to register all the paths.

.. note:: Keep in mind that you need to have the virtual environment activated for all the following commands

Installing Required Libraries
-----------------------------

Next install the required libraries::

    pip install --upgrade wheel
    pip install --upgrade pip
    pip install poetry==1.8.2
    poetry install

Adjusting Default Settings
--------------------------
To get your instance running in production you need to create your production settings file in **nextcloudappstore/settings/production.py** which overwrites and enhances the settings defined in **nextcloudappstore/settings/base.py**. The production settings file is excluded from version control. For a basic configuration take a look at :ref:`an example production configuration <production-configuration>`

Then set the file as the active settings file::

    export DJANGO_SETTINGS_MODULE=nextcloudappstore.settings.production


Creating the Database Schema
----------------------------
After all settings are adjusted, create the database schema by running the following command::

    python manage.py migrate

Creating an Admin User
----------------------
To create the initial admin user and verify his email, run the following command::

    python manage.py createsuperuser --username admin --email admin@admin.com
    python manage.py verifyemail --username admin --email admin@admin.com

The first command will ask for the password.

Loading Initial Data
--------------------
To pre-populate the database with categories and other data run the following command::

    python manage.py loaddata nextcloudappstore/core/fixtures/*.json

Initializing Translations
-------------------------
To import all translations run::

    python manage.py compilemessages
    python manage.py importdbtranslations

Building the Frontend
---------------------

To build the frontend run::

    npm ci
    npm run build

Placing Static Content
----------------------
Django web apps usually ship static content such as JavaScript, CSS and images inside the project folder's apps. In order for them to be served by your web server they need to be gathered and placed inside a folder accessible by your server. To do that first create the appropriate folders::

    sudo mkdir -p /var/www/production-domain.com/static/
    sudo mkdir -p  /var/www/production-domain.com/media/

Then copy the files into the folders by executing the following commands::

    sudo chown -R $(whoami):users /var/www
    python manage.py collectstatic
    sudo chown -R www-data:www-data /var/www

This will place the contents inside the folder configured under the key **STATIC_ROOT** and **MEDIA_ROOT** inside your **nextcloudappstore/settings/production.py**

Configuring the Web-Server
--------------------------
First install Apache and mod_wsgi::

    sudo apt-get install apache2 libapache2-mod-wsgi-py3

Then adjust the config in **/etc/apache2/sites-enabled/default.conf** and add the following configuration to your **VirtualHost** section:

.. code-block:: apache

    <VirtualHost *:80>

    WSGIDaemonProcess apps python-home=/path/to/appstore/.venv python-path=/path/to/appstore
    WSGIProcessGroup apps
    WSGIScriptAlias / /path/to/appstore/nextcloudappstore/wsgi.py
    WSGIPassAuthorization On
    Alias /static/ /var/www/production-domain.com/static/
    Alias /schema/apps/info.xsd /path/to/appstore/nextcloudappstore/api/v1/release/info.xsd
    Alias /schema/apps/database.xsd /path/to/appstore/nextcloudappstore/api/v1/release/database.xsd

    <Directory /path/to/appstore/nextcloudappstore>
        <Files wsgi.py>
            Require all granted
        </Files>
    </Directory>

    <Directory /path/to/appstore/nextcloudappstore/api/v1/release>
        <Files info.xsd>
            Require all granted
            Header always set X-Content-Type-Options nosniff
            Header always set X-XSS-Protection: 1; mode=block
        </Files>
        <Files database.xsd>
            Require all granted
            Header always set X-Content-Type-Options nosniff
            Header always set X-XSS-Protection: 1; mode=block
        </Files>
    </Directory>

    <Directory /var/www/production-domain.com/static/>
        Require all granted
        AllowOverride None
        Header always set X-Content-Type-Options nosniff
        Header always set X-XSS-Protection: 1; mode=block
    </Directory>

    <Directory /var/www/production-domain.com/media/>
        Require all granted
        AllowOverride None
        Header always set X-Content-Type-Options nosniff
        Header always set X-XSS-Protection: 1; mode=block
    </Directory>

    </VirtualHost>

.. note:: Your configuration will look different depending on where you place your static files and if you enable SSL. This is just a very minimal non HTTPS example.

.. note:: It could be that you need to enable **mod_headers**. To do this simply run **sudo a2enmod headers**

Finally restart Apache::

    sudo systemctl restart apache2

Logging
-------

Depending on where you have configured the log file location, you need to give your web server access to it. By default the logfile is in the main directory which also contains the **manage.py** and **README.rst**.

First create the log file::

    touch appstore.log

**Apache**:

Then give your web server access to it::

    sudo chown www-data:www-data appstore.log

Afterwards restart your web server::

    sudo systemctl restart apache2

Configure Social Logins
-----------------------
Once the App Store is up and running social login needs to be configured. The App Store uses `django-allauth <https://docs.allauth.org/en/latest/>`_ for local and social login. In order to configure these logins, most providers require you to register your app beforehand.

**GitHub**

GitHub is currently the only supported social login. In order to register the App Store, go to `your application settings page <https://github.com/settings/applications/new>`_ and enter the following details:

* **Application name**: Nextcloud App Store
* **Homepage URL**: https://apps.nextcloud.com
* **Authorization callback URL**: https://apps.nextcloud.com/github/login/callback/

Afterwards your **client ID** and **client secret** are displayed. These need to be saved inside the database. To do that, either log into the admin interface, change your site's domain and add GitHub as a new social application or run the following command::

    python manage.py setupsocial --github-client-id "CLIENT_ID" --github-secret "SECRET" --domain apps.nextcloud.com

.. note:: The above mentioned domains need to be changed if you want to run the App Store on a different server.

.. note:: For local testing use localhost:8000 as domain name. Furthermore the confirmation mail will also be printed in your shell that was used to start the development server.


.. _prod_install_release_sync:

Sync Nextcloud Releases from GitHub
-----------------------------------

The App Store needs to know about Nextcloud versions because:

* app releases are grouped by app version on the app detail page
* you can :ref:`access a REST API to get all available versions <api-all-platforms>`

Before **3.2.0** releases were imported either manually or via the a shipped JSON file. This process proved to be very tedious. In **3.2.0** a command was introduced to sync releases (git tags) directly from GitHub.

The GitHub API now requires you to be authenticated so you need to `obtain and configure a GitHub OAuth2 token <https://help.github.com/articles/git-automation-with-oauth-tokens/>`_ before you run the sync command.

After obtaining the token from GitHub, add it anywhere in your settings file (**nextcloudappstore/settings/production.py**), e.g.:

.. code-block:: python

    GITHUB_API_TOKEN = '4bab6b3dfeds8857371a48855dse87d38d4b7e65'

You can run the command by giving it the oldest supported Nextcloud version::

     python manage.py syncnextcloudreleases --oldest-supported="12.0.0"

All existing versions prior to this release will be marked as not having a release, new versions will be imported and the latest version will be marked as current version.

You can also do a test run and see what kind of versions would be imported::

     python manage.py syncnextcloudreleases --oldest-supported="12.0.0" --print

To automate syncing you might want to add the command as a cronjob and schedule it every hour.

.. note:: Only one sync command should be run at a time, otherwise race conditions might cause unpredictable results. To ensure this use a proper cronjob daemon that supports running only one command at a time, for instance `SystemD timers <https://wiki.archlinux.org/index.php/Systemd/Timers>`_

.. note:: If run the command outside of your virtual environment you need to prefix the full path to the desired Python executable, e.g.

::

    poetry run ./manage.py syncnextcloudreleases --oldest-supported="12.0.0"

.. _prod_install_apps_json:

Serving the App List from Files
-------------------------------

Nextcloud servers download :ref:`the list of all apps <api-all-releases>` often, and building it takes seconds. To keep that work away from the web server, build the list in the background and let the web server send it as a file::

    python manage.py buildappsjson --community=/var/www/production-domain.com/api/v1/apps.json

The command writes the list without enterprise-only apps to ``--community`` and the list with them to ``--enterprise``, each with a gzipped copy next to it. Both lists are built from one snapshot of the database, and either option can be left out. A list that has not changed is not rewritten, so its ETag stays the same, and a file or gzipped copy that does not hold the list is. Each file is replaced in one step, so the web server never sends a partly written one. The two lists get file times of different parity, so a web server that derives the ETag from the file time and size, as nginx does, never gives both lists the same ETag.

If a list is empty, or has more than 10% fewer apps or releases than the file it would replace, the command writes neither list and fails. Apps that became enterprise-only do not count as missing from a list without them. Run it with ``--force`` to write the lists anyway, for instance once on a new store without apps, or for the first run after an upgrade from a version that listed every release of an app, since that file has far more releases.

Schedule the command as a cronjob, for instance every 15 minutes, as a user that may write to the directories of both files, and let the web server answer **/api/v1/apps.json** from the community file. No other job may write these files. A run that starts while another one writes to the same directory stops. A failed run exits with status 1 and says why on stderr, so make sure the cron mail or your monitoring sees it. With ``--verbosity 0`` a successful run prints nothing.

With ``--community`` the command also writes **screenshots.json** and a gzipped copy next to that list: the screenshots of all apps, including enterprise-only apps and apps without a release, in the shape of apps.json. The `image proxy <https://github.com/nextcloud/usercontent.apps.nextcloud.com>`_ reads it to know which images to download, since the app pages show the screenshots of all these apps. It is replaced in one step and not rewritten when it has not changed, like the lists. Let the web server answer **/api/v1/screenshots.json** from it as a plain file, as it does for the community list.

.. note:: The enterprise file is meant for a web server that checks the subscription key itself. Keep it outside the web root. It lists the enterprise-only apps only while **ENABLE_ENTERPRISE_ONLY_APPS** is on, and otherwise holds the same list as the community file.

Any developer can mark a new app as enterprise-only, but only the enterprise-only apps of ISV partners reach servers with a subscription. Add the accounts of ISV partners to the **ISV publishers** group in the admin interface. The enterprise-only apps of other accounts are in neither list. A change of the group shows in the lists after the next run of the command.

Checking Subscription Keys
--------------------------

Nextcloud servers with a subscription send their key in the **X-NC-Subscription-Key** header. To give them the enterprise file without asking another service for every request, sync the valid keys in the background::

    python manage.py syncsubscriptionkeys

The command fetches the digests of the keys with a running subscription from **ENTERPRISE_SUBSCRIPTION_KEYS_ENDPOINT**, sending **ENTERPRISE_KEY_VALIDATION_API_KEY**, and writes them to **ENTERPRISE_SUBSCRIPTION_KEYS_FILE**. The endpoint answers with a JSON list of digests, one per key: the HMAC-SHA256 of the key with that API key as the secret, in lowercase hex. So neither the answer nor the file holds a subscription key. An answer with anything else in the list is refused. The file is replaced in one step, and a list that has not changed is not rewritten. If the answer fails, the command keeps the file and fails. It does the same if the answer has no keys, or fewer than half of the keys in the file, unless you run it with ``--force``. Schedule it like **buildappsjson**, for instance every 15 minutes, as a user that may write to the directory of the file. The user the App Store runs as needs to read the file. After changing **ENTERPRISE_KEY_VALIDATION_API_KEY**, run the command right away, since no key matches the digests made with the old one.

**/api/v1/internal/subscription-key-check** answers 204 if **ENABLE_ENTERPRISE_ONLY_APPS** is on and the key in the request is in that file, and 403 otherwise. It does not use the database, and it reads the file again after each sync. Let only the web server call it. With nginx in front of the App Store, which listens on 127.0.0.1:8000 here, and the enterprise file written to **/var/www/enterprise/api/v1/apps.json**, for instance, with the ``map`` in the ``http`` block and the locations in the ``server`` block::

    map $http_x_nc_subscription_key $has_subscription_key {
        default 1;
        "" 0;
    }

    location = /api/v1/apps.json {
        try_files nonexistent @apps_json_$has_subscription_key;
    }

    location @apps_json_0 {
        root /var/www/production-domain.com;
        try_files $uri =404;
        gzip_static on;
    }

    location @apps_json_1 {
        auth_request /_subscription_key_check;
        error_page 401 403 500 502 503 504 = @apps_json_0;
        root /var/www/enterprise;
        try_files $uri @apps_json_0;
        gzip_static on;
    }

    location = /_subscription_key_check {
        internal;
        proxy_pass http://127.0.0.1:8000/api/v1/internal/subscription-key-check;
        proxy_pass_request_body off;
        proxy_set_header Content-Length "";
        proxy_set_header Host $host;
        proxy_connect_timeout 2s;
        proxy_read_timeout 5s;
    }

    location ^~ /api/v1/internal/ {
        return 404;
    }

A server whose key is refused, or a check that fails, gets the community file and never an error. Remove the header with ``proxy_set_header X-NC-Subscription-Key "";`` on every other location that passes requests to the App Store, so the App Store does not check keys itself and a proxy cache cannot mix the lists.

Only **/api/v1/apps.json** has an enterprise list. Once the header is removed, the other routes that leave out enterprise-only apps for servers without a valid key, such as **/api/v1/appapi_apps.json** and **/api/v1/platform/<version>/apps.json**, leave them out for every server. Nextcloud servers that send the key get their apps from /api/v1/apps.json, and AppAPI does not send the key.

Keeping Up To Date
------------------
Updating an instance is scripted in **scripts/maintenance/update.sh**. Depending on your distribution you will have to adjust the scripts contents.

For Ubuntu you can run the provided script::

    git pull --rebase origin master
    sudo chown -R $(whoami):users /var/www
    bash scripts/maintenance/update.sh apache
    sudo chown -R www-data:www-data /var/www

.. note:: The above commands assume that your static content is located in **/var/www**

Monitoring
----------
By default monitoring the application via New Relic is supported by simply placing a file called **newrelic.ini** into the base folder (the folder that also contains the **manage.py** file).

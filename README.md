# Activity Tracker Design Document
## Overview 

The goal is to design a basic activity tracker that tracks three categories of activity and displays them via a calendar view using bars on the calendar days to represent each type of activity. The main interface will be a screen to check off types of activity. Each activity will have a score assigned. The web interface should be reactive so it works well on phones, tablets, laptops, and desktops. It should have a database backend, duckdb or sqlite (open question), and have a config section where acitivites can be added and scores changed. The end goal is to have a calendar view with day, week, and month options so that the user can view their activity levels and compare to (not a tracked metric and won't be) how they physically feel after certain levels of activity.

## Design Specs

This should be a docker first application written in Python using Gnuicorn to serve the web site. OIDC should be the authenrication method from the state. Security is important and nothing should be exposed that would allow a bad actor to use the site. 

## TODO

[ ] Choose DB
[ ] Define categories
[ ] Define activities
[ ] Design interface
[ ] OIDC Intergration

## Categories and Activities

### Home
- Morning Routine: Score 1
- Made Myself Food: Score 1
- Washed the Dishes: Score 1
- Other Housework: Score 1
- Other Activities: Score 1 

### Exercise
- Mila Workout: Score 1
- Went to the Gym: Score 2
- Walked the Dog: Score 2

### Out of the House
- Short Trip (Church or Appointment): Score 1
- Medium Trip (Mall or Errands): Score 2
- Long Trip (All Day): Score 3

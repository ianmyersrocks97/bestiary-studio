using UnityEngine;

public class WorldDirector
{
    public float RoutePosition;
    public float GaitPhase;
    public float GaitAmount;
    public float Direction = 1;
    public float TurnBlend;

    private float routePhase, clockSpeed;

    public void Reset()
    {
        RoutePosition = 0;
        GaitPhase = 0;
        GaitAmount = 0;
        Direction = 1;
        TurnBlend = 1;
        routePhase = clockSpeed = 0;
    }

    public void Tick(SelfieCalibration c, bool walking, bool reducedMotion, float dt, bool ambientPacing = false)
    {
        if (float.IsNaN(dt) || float.IsInfinity(dt))
        {
            dt = 0;
        }

        if (c == null)
        {
            RoutePosition = Mathf.Clamp(RoutePosition, 0, 0);
            return;
        }

        c.Clamp();
        dt = Mathf.Clamp(dt, 0, .1f);
        float halfLength = c.route_half_length;
        float speed = c.route_speed;

        bool advance = walking && !reducedMotion && (c.movement_mode == "pacing" || ambientPacing) && c.camera_mode != "fixed";

        float rate = halfLength > .01f && advance ? speed / halfLength : 0;
        clockSpeed = Mathf.MoveTowards(clockSpeed, rate, dt * .7f);
        float previous = RoutePosition;
        routePhase = Mathf.Repeat(routePhase + clockSpeed * dt, Mathf.PI * 2);
        float desired = halfLength * Mathf.Sin(routePhase);
        RoutePosition = Mathf.MoveTowards(RoutePosition, desired, dt * Mathf.Max(.1f, speed));
        float velocity = dt > 0 ? (RoutePosition - previous) / dt : 0;
        float amount = speed > .001f ? Mathf.Clamp01(Mathf.Abs(velocity) / speed) : 0;
        GaitAmount = Mathf.Lerp(GaitAmount, amount, 1 - Mathf.Exp(-dt * 7));
        GaitPhase = Mathf.Repeat(GaitPhase + Mathf.Abs(velocity) * dt * 7, Mathf.PI * 200);
        Direction = Mathf.Lerp(Direction, Mathf.Cos(routePhase), 1 - Mathf.Exp(-dt * 4));
        TurnBlend = advance ? 1 - amount : 0;
    }
}
